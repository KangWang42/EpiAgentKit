# 把整理好的数据写成一份供程序读取的 CSV 和一份供研究者审阅的 Excel。
# 需要 openxlsx。data 与 dictionary 为数据框，stem 为不含扩展名的路径，keys 为编号列的英文名。
# dictionary 中 review_only 为 TRUE 的变量只写入 Excel。
# log 为处理记录，每条规则一行：stage 环节、item 涉及内容、problem 发现的问题、action 处理方式、count 影响数量、
# unit 计数单位、before 和 after 处理前后的数量、change 不能用前后数量表示的变动、basis 依据。year 为年份列的英文名，用于列出分年有值比例。
# extra 为附加工作表：list(工作表名 = 数据框)。

OVERVIEW_FROM <- 31L # 变量达到此数时加入类别总览
KEY_COLOR <- "#D9D9D9"
EMPTY_COLOR <- "#FF9F9F" # 某一年全部为空
GROUP_COLORS <- paste0("#", c(
  "BDD7EE", "E2C48D", "FFE699", "F8CBAD", "C6E0B4", "D9C3EC", "FFB3B3", "A9E3DD",
  "F4E04D", "9DC3E6", "F4B183", "F7B6D2", "A9D18E", "FF9F9F", "FFD966", "B4C7F7",
  "D5B8A0", "8FD9F0", "E6E08A", "C5A3D9", "C9D3DC", "8CD6A8"
))

write_research_data <- function(data, dictionary, stem, keys, log = NULL, year = NULL, extra = list()) {
  about <- research_arrange(data, dictionary, keys)
  data <- research_values(as.data.frame(data)[about$name])
  groups <- unique(about$group)
  colors <- c(KEY_COLOR, rep_len(GROUP_COLORS, length(groups) - 1L))
  names(colors) <- groups
  is_key <- about$name %in% keys
  sheets <- unique(about$sheet[!is_key])
  if (!length(sheets)) sheets <- "数据"
  dir.create(dirname(stem), recursive = TRUE, showWarnings = FALSE)

  book <- openxlsx::createWorkbook()
  openxlsx::modifyBaseFont(book, fontSize = 10, fontName = "微软雅黑")
  if (nrow(about) >= OVERVIEW_FROM) research_overview(book, about, colors, length(sheets) > 1L)
  research_variables(book, about, colors, data, length(sheets) > 1L, keys)
  if (NROW(log)) research_log(book, log)
  if (!is.null(year)) research_yearly(book, about, colors, data, keys, year)
  for (sheet in sheets) {
    shown <- is_key | about$sheet == sheet
    research_sheet(book, sheet, about[shown, ], colors, data[shown], length(keys))
  }
  for (title in names(extra)) research_extra(book, title, extra[[title]])
  # openxlsx 会登记并不存在的绘图文件，openpyxl 因此无法读取，保存前去掉
  book$worksheets_rels <- lapply(book$worksheets_rels, function(x) x[!grepl("drawing", x, ignore.case = TRUE)])
  paths <- paste0(stem, c(".csv", ".xlsx"))
  openxlsx::saveWorkbook(book, paths[2], overwrite = TRUE)

  data <- data[!about$review_only]
  is_time <- vapply(data, inherits, logical(1), "POSIXct")
  data[is_time] <- lapply(data[is_time], format, "%Y-%m-%d %H:%M:%S")
  connection <- file(paths[1], "wb")
  on.exit(close(connection))
  writeBin(as.raw(c(0xEF, 0xBB, 0xBF)), connection) # 使 Excel 正确识别中文
  is_text <- vapply(data, is.character, logical(1))
  data[is_text] <- lapply(data[is_text], enc2utf8)
  utils::write.table(data, connection, sep = ",", na = "", row.names = FALSE, qmethod = "double", fileEncoding = "")
  invisible(paths)
}

# 核对变量说明，编号列在最前，同一工作表内同类变量相邻
research_arrange <- function(data, dictionary, keys) {
  about <- as.data.frame(dictionary, stringsAsFactors = FALSE)
  if (!nrow(data)) stop("数据没有记录")
  if (!"sheet" %in% names(about)) about$sheet <- "数据"
  about$sheet[is.na(about$sheet) | about$sheet == ""] <- "数据"
  for (field in setdiff(c("unit", "note"), names(about))) about[[field]] <- NA_character_
  review_only <- if ("review_only" %in% names(about)) as.logical(about$review_only) else rep(FALSE, nrow(about))
  about$review_only <- NULL
  about[] <- lapply(about, function(x) replace(as.character(x), !is.na(x) & x == "", NA))
  required <- about[c("name", "label", "group")]
  if (anyNA(required)) stop("变量说明缺少英文列名、中文名或类别")
  if (anyDuplicated(about$name)) stop("英文列名重复：", toString(unique(about$name[duplicated(about$name)])))
  different <- c(setdiff(about$name, names(data)), setdiff(names(data), about$name))
  if (length(different)) stop("数据与变量说明不一致：", toString(different))
  if (length(setdiff(keys, about$name))) stop("编号列不存在：", toString(setdiff(keys, about$name)))
  is_key <- about$name %in% keys
  about$review_only <- review_only %in% TRUE
  if (all(about$review_only[is_key])) stop("至少一个编号列须写入 CSV，才能与 Excel 对应")
  repeated <- duplicated(data.frame(ifelse(is_key, "", about$sheet), about$label))
  if (any(repeated)) stop("中文变量名重复：", toString(unique(about$label[repeated])))
  about$sheet[is_key] <- if (length(unique(about$sheet[!is_key])) > 1L) "各数据表" else "数据"
  id <- paste(about$sheet, about$group, sep = "\r")
  position <- order(!is_key, match(about$name, keys), match(about$sheet, unique(about$sheet)), match(id, unique(id)))
  about[position, c("name", "label", "group", "unit", "note", "sheet", "review_only")]
}

# 分类变量写标签，逻辑值写 0/1，时间按原有钟点写出
research_values <- function(data) {
  data[] <- lapply(data, function(x) {
    if (is.factor(x)) x <- as.character(x)
    if (is.logical(x)) x <- as.integer(x)
    if (is.character(x)) x[!is.na(x) & x == ""] <- NA
    if (inherits(x, "POSIXt")) x <- as.POSIXct(format(x, "%Y-%m-%d %H:%M:%S"), tz = "UTC")
    x
  })
  data
}

research_fill <- function(book, sheet, colors, groups, columns, bold = integer(), center = integer(), percent = integer()) {
  for (group in unique(groups)) {
    rows <- which(groups == group) + 1L
    style <- openxlsx::createStyle(fgFill = colors[[group]], border = "TopBottomLeftRight", borderColour = "#BFBFBF",
                                   valign = "center", wrapText = TRUE)
    openxlsx::addStyle(book, sheet, style, rows, columns, gridExpand = TRUE)
  }
  rows <- seq_along(groups) + 1L
  add <- function(style, cols) if (length(cols)) openxlsx::addStyle(book, sheet, style, rows, cols, gridExpand = TRUE, stack = TRUE)
  add(openxlsx::createStyle(textDecoration = "bold"), bold)
  add(openxlsx::createStyle(halign = "center"), center)
  # 用内置百分比格式；自定义格式会与时间列的格式编号冲突，使比例显示为日期
  add(openxlsx::createStyle(numFmt = "PERCENTAGE"), percent)
}

research_head <- function() {
  openxlsx::createStyle(textDecoration = "bold", halign = "center", valign = "center", wrapText = TRUE,
                        border = "TopBottomLeftRight", borderColour = "#BFBFBF")
}

research_overview <- function(book, about, colors, show_sheet) {
  id <- paste(about$sheet, about$group, sep = "\r")
  runs <- rle(id)
  first <- cumsum(c(1L, runs$lengths))[seq_along(runs$lengths)]
  table <- data.frame(所在表 = about$sheet[first], 类别 = about$group[first], 变量数 = runs$lengths, 包含的变量 = mapply(
    function(from, n) {
      labels <- about$label[seq(from, length.out = n)]
      paste0(paste(utils::head(labels, 12), collapse = "、"), if (n > 12) sprintf(" 等 %d 个", n))
    }, first, runs$lengths
  ))
  if (!show_sheet) table <- table[-1]
  openxlsx::addWorksheet(book, "类别总览")
  openxlsx::writeData(book, "类别总览", table, headerStyle = research_head())
  openxlsx::setColWidths(book, "类别总览", seq_along(table), c(if (show_sheet) 16, 27, 9, 110))
  research_fill(book, "类别总览", colors, about$group[first], seq_along(table), bold = 1L + show_sheet, center = 2L + show_sheet)
}

# 返回变量的类型和取值范围
research_describe <- function(x, is_id) {
  x <- x[!is.na(x)]
  if (!length(x)) return(c(NA, "全部为空"))
  if (inherits(x, c("Date", "POSIXct"))) return(c("日期", paste(format(min(x), "%Y-%m-%d"), "至", format(max(x), "%Y-%m-%d"))))
  distinct <- table(x)
  if (is_id) return(c("编号", sprintf("共 %s 个", research_count(length(distinct)))))
  if (is.numeric(x)) {
    if (all(x %in% 0:1)) return(c("是否", if (length(distinct) == 2) "0、1" else paste("仅有", x[1])))
    return(c("数值", sprintf("%s 至 %s，中位数 %s", research_number(min(x)), research_number(max(x)), research_number(stats::median(x)))))
  }
  if (length(distinct) <= 10 && max(nchar(names(distinct))) <= 20) {
    return(c("分类", paste(names(distinct)[order(-distinct, names(distinct))], collapse = "、")))
  }
  c("文字", sprintf("共 %s 种", research_count(length(distinct))))
}

research_number <- function(x) {
  if (x != 0 && abs(x) < 0.01) return(sprintf("%.2g", x))
  sub("\\.?0+$", "", sprintf("%.2f", x))
}

research_count <- function(x) format(x, big.mark = ",", scientific = FALSE, trim = TRUE)

# 处理记录：每条规则一行，写成可直接阅读的文字，同一环节用同一种颜色
research_log <- function(book, log) {
  log <- research_values(as.data.frame(log, stringsAsFactors = FALSE))
  for (field in setdiff(c("count", "unit", "before", "after", "change", "basis"), names(log))) log[[field]] <- NA
  log$unit[is.na(log$unit)] <- "条"
  known <- !is.na(log$before) & !is.na(log$after)
  count <- ifelse(is.na(log$count), abs(log$after - log$before), log$count)
  moved <- known & log$before != log$after
  change <- as.character(log$change)
  change[known & !moved] <- "数量不变"
  share <- abs(log$after - log$before) / log$before
  share <- ifelse(share >= 0.001, sprintf(" %.1f%%", share * 100), "不足 0.1%")
  change[moved] <- with(log[moved, ], sprintf(
    "%s → %s（%s%s）", vapply(before, research_count, ""), vapply(after, research_count, ""),
    ifelse(after > before, "增加", "减少"), share[moved]
  ))
  table <- data.frame(环节 = log$stage, 涉及内容 = log$item, 发现的问题 = log$problem, 处理方式 = log$action,
                      影响数量 = paste(vapply(count, research_count, ""), log$unit), 处理前后变动 = change, 依据 = log$basis)
  research_extra(book, "处理记录", table, c(16, 26, 44, 44, 20, 34, 40))
  stages <- unique(log$stage)
  for (i in seq_along(stages)) {
    openxlsx::addStyle(book, "处理记录", openxlsx::createStyle(fgFill = GROUP_COLORS[(i - 1) %% length(GROUP_COLORS) + 1]),
                       which(log$stage == stages[i]) + 1L, 1:2, gridExpand = TRUE, stack = TRUE)
  }
  openxlsx::addStyle(book, "处理记录", openxlsx::createStyle(textDecoration = "bold"), seq_len(nrow(table)) + 1L, 1, stack = TRUE)
  openxlsx::addStyle(book, "处理记录", openxlsx::createStyle(halign = "center"), seq_len(nrow(table)) + 1L, 5:6,
                     gridExpand = TRUE, stack = TRUE)
}

# 分年有值比例：只列有缺失的变量，全部为空的年份标红，并用文字提示年度差异
research_yearly <- function(book, about, colors, data, keys, year) {
  years <- sort(unique(data[[year]]))
  shown <- !about$name %in% c(keys, year) & vapply(data, anyNA, logical(1))
  if (!any(shown)) return(invisible())
  shares <- t(vapply(data[shown], function(x) vapply(years, function(y) mean(!is.na(x[data[[year]] %in% y])), 0), numeric(length(years))))
  if (length(years) == 1L) shares <- t(shares)
  hint <- apply(shares, 1, function(x) {
    empty <- which(x == 0)
    gap <- max(x) - min(x)
    if (length(empty) == length(years)) return("各年全部为空")
    if (length(empty)) return(paste(research_periods(years, empty), "年全部为空"))
    if (gap >= 0.2) sprintf("各年最多相差 %.0f 个百分点", gap * 100) else NA_character_
  })
  table <- data.frame(about$group[shown], about$label[shown], shares, colMeans(!is.na(data[shown])), hint)
  names(table) <- c("类别", "变量", years, "合计", "提示")
  title <- "分年有值比例"
  ratio <- seq_len(length(years) + 1L) + 2L
  research_extra(book, title, table, c(27, 36, rep(9, length(ratio)), 40))
  book$worksheets[[length(book$worksheets)]]$autoFilter <- sprintf('<autoFilter ref="A1:%s%d"/>', openxlsx::int2col(length(table)), nrow(table) + 1L)
  openxlsx::freezePane(book, title, firstActiveRow = 2, firstActiveCol = 3)
  research_fill(book, title, colors, about$group[shown], 1:2, bold = 2L)
  rows <- seq_len(nrow(table)) + 1L
  openxlsx::addStyle(book, title, openxlsx::createStyle(numFmt = "PERCENTAGE", halign = "center"), rows, ratio, gridExpand = TRUE, stack = TRUE)
  empty <- which(shares == 0, arr.ind = TRUE)
  if (nrow(empty)) openxlsx::addStyle(book, title, openxlsx::createStyle(fgFill = EMPTY_COLOR), empty[, 1] + 1L, empty[, 2] + 2L, stack = TRUE)
}

# 连续三年及以上写成起止年份
research_periods <- function(years, positions) {
  runs <- split(positions, cumsum(c(TRUE, diff(positions) != 1)))
  paste(vapply(runs, function(i) {
    if (length(i) > 2) sprintf("%s 至 %s", years[i[1]], years[i[length(i)]]) else paste(years[i], collapse = "、")
  }, ""), collapse = "、")
}

research_variables <- function(book, about, colors, data, show_sheet, keys) {
  described <- mapply(research_describe, data, about$name %in% keys | about$review_only)
  ones <- vapply(data, function(x) {
    if (is.numeric(x) && !all(is.na(x)) && all(x %in% c(0, 1, NA))) mean(x, na.rm = TRUE) else NA_real_
  }, numeric(1))
  table <- data.frame(
    所在表 = about$sheet, 类别 = about$group, 变量 = about$label, 英文列名 = ifelse(about$review_only, "不写入 CSV", about$name),
    类型 = described[1, ], 单位 = about$unit, 取值范围 = described[2, ], 说明 = about$note,
    有值比例 = colMeans(!is.na(data)), 取值为1的比例 = ones
  )
  if (!show_sheet) table <- table[-1]
  openxlsx::addWorksheet(book, "变量说明")
  openxlsx::writeData(book, "变量说明", table, headerStyle = research_head(), withFilter = TRUE)
  openxlsx::setColWidths(book, "变量说明", seq_along(table), c(if (show_sheet) 16, 27, 36, 30, 9, 13, 34, 72, 11, 13))
  openxlsx::freezePane(book, "变量说明", firstActiveRow = 2, firstActiveCol = 3 + show_sheet)
  research_fill(book, "变量说明", colors, about$group, seq_along(table), bold = 2L + show_sheet,
                center = c(4L, 5L, 8L, 9L) + show_sheet, percent = c(8L, 9L) + show_sheet)
}

# 汇总、待核对记录等附加表，表头加粗，不着色
research_extra <- function(book, title, table, widths = NULL) {
  table <- research_values(as.data.frame(table, check.names = FALSE))
  openxlsx::addWorksheet(book, title)
  openxlsx::writeData(book, title, table, headerStyle = research_head(), borders = "all", borderColour = "#BFBFBF")
  openxlsx::addStyle(book, title, openxlsx::createStyle(valign = "center", wrapText = TRUE), seq_len(nrow(table)) + 1L,
                     seq_along(table), gridExpand = TRUE, stack = TRUE)
  openxlsx::setColWidths(book, title, seq_along(table), if (is.null(widths)) research_widths(table) else widths)
  openxlsx::freezePane(book, title, firstRow = TRUE)
}

research_widths <- function(data) {
  widths <- vapply(data, function(x) max(0L, nchar(as.character(utils::head(x, 200))), na.rm = TRUE), numeric(1))
  pmin(pmax(14, widths + 2), 30)
}

research_sheet <- function(book, sheet, about, colors, data, key_count) {
  columns <- seq_along(data)
  last_row <- nrow(data) + 2L
  has_unit <- !is.na(about$unit) & about$unit != ""
  heads <- rbind(about$group, paste0(about$label, ifelse(has_unit, paste0("\n（", about$unit, "）"), "")))
  openxlsx::addWorksheet(book, sheet)
  openxlsx::writeData(book, sheet, as.data.frame(heads), colNames = FALSE)
  openxlsx::writeData(book, sheet, data, startRow = 3, colNames = FALSE)
  openxlsx::setColWidths(book, sheet, columns, research_widths(data))
  openxlsx::setRowHeights(book, sheet, 1:2, c(32, 64))
  openxlsx::freezePane(book, sheet, firstActiveRow = 3, firstActiveCol = key_count + 1)
  # addFilter() 只登记表头一行，这里写明完整的数据范围
  filter_range <- sprintf("A2:%s%d", openxlsx::int2col(length(data)), last_row)
  book$worksheets[[length(book$worksheets)]]$autoFilter <- sprintf('<autoFilter ref="%s"/>', filter_range)
  runs <- rle(about$group)
  end <- cumsum(runs$lengths)
  for (i in seq_along(end)) {
    cols <- seq(end[i] - runs$lengths[i] + 1L, end[i])
    color <- colors[[runs$values[i]]]
    head_style <- research_head()
    head_style$fill <- openxlsx::createStyle(fgFill = color)$fill
    openxlsx::addStyle(book, sheet, head_style, 1:2, cols, gridExpand = TRUE)
    openxlsx::conditionalFormatting(book, sheet, cols, 3:last_row, style = openxlsx::createStyle(bgFill = color),
                                    rule = sprintf("LEN(%s3)>0", openxlsx::int2col(cols[1])))
  }
}
