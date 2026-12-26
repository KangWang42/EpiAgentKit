# R 分析代码约定

既有项目沿用可复现的规范。新项目以 tidyverse 贯穿读入、整理、建模、批处理和表图，数据规模、算法或锁定版本确有需要时才局部换用等价实现并说明原因。运行前逐个检查受影响脚本。

## 脚本与版面

- `run_pipeline.R` 从项目根显式调用正式脚本。使用相对路径，按需读取 `00_setup.R`，不用 `setwd()`、`rm(list = ls())` 或通配符发现脚本。实际使用的包各写一行 `library()`，少数调用直接写 `pkg::fun()`。禁用 `<<-` 改全局状态，禁用 `attach()`。不成批静音包加载和警告。
- 主要阶段用 RStudio 可折叠中文标题，如 `# 数据导入 --------------`。中文注释解释口径、约束和不明显的选择。用 2 空格缩进、`<-` 赋值、`TRUE` 和 `FALSE`，运算符两侧和逗号后留空格。行宽不超过 120 字符，长参数按含义分行，逐行列参数时右括号独立成行。
- 新脚本用 `|>` 和匿名函数 `\(x)`，每个管道步骤独立成行。已有 `%>%` 脚本保持一致。按列变换用 `across()`，逐行筛选用 `if_any()` 或 `if_all()`，条件赋值用 `if_else()` 或 `case_when()`。宽长表转换用 `pivot_longer()` 和 `pivot_wider()`，拼接用 `str_glue()`。

## 从数据到分析集

读 CSV 时为 ID、日期及易误判字段指定 `col_types`，ID 用字符型保留前导零。`na` 只列来源证实的缺失码。SPSS 和 Stata 文件用 `haven` 读取，按字典处理值标签，区分标签与数值。按真实格式解析日期并核对新增缺失。新项目读入后用 `rename()` 统一英文 `snake_case`，保留中文变量标签、因子水平和表图标签。已有项目不批量改名。

按研究对象、主题、时间、阶段命名对象，如 `data_demo_2018`、`data_baseline`、`model_primary`、`table_baseline`。同类名称顺序一致，避免 `df1`、`tmp` 等无意义编号。数据和结果用名词，函数用动词。连续变换放在管道中，只保留有明确分析用途或确需复用的对象。只有复用、迭代、独立研究概念或复杂算法才提取函数，不按行数拆解线性脚本。

连接时按实际键写 `join_by()` 和 `relationship`。每条记录必须匹配一行时用 `inner_join(x, lookup, by = join_by(key), relationship = "many-to-one", unmatched = c("error", "drop"))`。允许未匹配时用 `left_join(..., relationship = "many-to-one")` 并报告左表未匹配数。此时 `unmatched = "error"` 检查的是右表未使用的键。确需一对多或多对多时明确声明关系，核实重复、行数变化及分析单位。分组优先用 `.by`，持续分组后显式解除，防止后续计算继承。

## 批处理、模型与结果

先定义变量向量或参数表。单输入、成对输入和多列参数分别用 `map()`、`map2()` 和 `pmap()`。标量指定 `map_dbl()` 等返回类型，合并数据框用 `map() |> list_rbind()`，保存文件用 `walk()` 系列。顺序依赖前一步时用 `for` 和 `seq_along()`。分组建模用 `nest(.by = group)`，把模型、结果和分组键保存在一起。若某组估计失败，保留组别和失败原因，不以空值静默丢组。

用 `broom::tidy()` 按 `term` 名称取系数、区间和 P 值，确认参照组、变换与量纲。对数尺度的比值类结果才用 `exponentiate = TRUE, conf.int = TRUE`。模型整体指标用 `glance()`，个体预测用 `augment()`。不按矩阵行列号取数。优先从模型对象用 `gtsummary` 或 `compareGroups` 生成表格，重复导出用 `compareGroups()` 和 `createTable()` 计算一次，同源输出。

## 检查位置与正文

入口检查外部参数和文件。连接、样本流、事件数和模型收敛等科学约束在实际变换处核对。`if` 处理真实分支，稳定约束破坏时停止，不在各层重复预检或硬编码当前批次样本量。逐项检查完整日志，已查明无影响的警告只在具体调用处处理并记录原因。删除调试打印和已弃用代码，无需展示的返回值赋值或用 `invisible()` 处理。

`02_code/` 只放正式数据处理、分析、结果写入及直接统计表图代码。长正文放在 `paper/` 的 Markdown、Quarto 或 R Markdown 文件，装配脚本读正文与结果，不堆长字符向量。长期检查放 `tests/` 或 `checks/`，一次性验收放 `09_backup/workbench/`。文件结构、显示与结果核验在生成后实际执行，避免把核验程序写进分析主线。

## 风格检查

项目环境已有 `styler` 和 `lintr` 时，修改后对受影响脚本做一次只读检查，不自动改写用户文件：

```r
styler::style_file("02_code/03_models.R", dry = "on")   # 只报告会调整的格式，不修改文件
lintr::lint("02_code/03_models.R",
            linters = lintr::linters_with_defaults(
              line_length_linter = lintr::line_length_linter(120),
              object_name_linter = NULL   # 允许已有项目的中文列名
            ))
```

逐条处理报告的问题；确属项目既有约束的，不为消除提示而改写。没有这两个包时按本文件人工检查，不自行安装。
