# 示例：假绿、白屏与测试库首案

> 适用于 ai-experience-library v2.0.0。案例格式、索引与写入以 `SKILL.md`、`references/protocol-v3.4.md` 和实际脚本为准。
> 示例不是标准答案。真实项目必须使用自己的证据；真实案例库保持只读，示例写入只发生在测试库。

## 示例一：报告说“已修复”，但缺“资产”

`report.md`：

```markdown
# 修复报告

## 登录页白屏

已修复。截图与接口均通过。

- 新坑：无
- 旧线：单文件编译通过不等于应用可启动
```

运行：

```bash
python scripts/check_report_sediment.py report.md
```

输出：

```text
FAIL report.md
  - （全文）: 缺 资产
```

补上资产再跑：

```markdown
- 资产：scripts/verify_login_ui.py（真启动登录页 + 业务页，断言首屏容器与控制台）
```

输出：

```text
PASS report.md
```

要点：三节格式只在用户或项目明确要求时使用。脚本只验三节是否都在，不验内容真伪，也不替代真实验证。

## 示例二：单文件编译过了，但整页白屏

信号：改了入口文件、路由或全局注册后，单个文件返回 200，但整页白屏；或 UI 闸门所有页面同时失败，而构建没有报错。

动作：

1. 用 `search_memory.py` 按“入口/全局注册/白屏”检索案例库。
2. 打开候选详情，先判断环境与根因是否同形，再按“检查”节执行：
   - 启动开发服务器；
   - 打开登录页和至少一个业务页；
   - 断言应用容器出现、控制台无未捕获错误；
   - 临时移除 import，确认首屏检查变红，再恢复。
3. 不把“单文件编译 200”作为通过判据。

要点：局部闸门绿不等于用户路径可用；最后一公里必须直接检查应用和最终产物。

## 示例三：从空测试库创建第一个案例

### 1. 初始化测试库

命令在 Skill 根目录执行；从其他目录调用时使用脚本绝对路径。

```bash
TEST_BOOK="$HOME/.ai-casebook-test/default"

if [ ! -e "$TEST_BOOK" ]; then
  python scripts/init_casebook.py --target "$TEST_BOOK"
fi

python scripts/check_casebook.py --casebook "$TEST_BOOK" --mode auto
```

测试库必须是测试根 `~/.ai-casebook-test` 下的独立子目录。已有库不覆盖，不使用 `--force`。

### 2. 等待真实触发

例如：同一问题调试超过两轮，或你说过“验证通过”，后来结论被推翻。未触发时写“本次无需沉淀”，不要为了示例编事故。

### 3. 查重并读候选

```bash
python scripts/search_memory.py --casebook "$TEST_BOOK" \
  --query "未解析退出码 误报验证通过" --limit 5

python scripts/sediment.py probe --casebook "$TEST_BOOK" \
  --query "未解析退出码 误报验证通过"
```

读完全部候选详情后再判断：同根因用 `append`；确实没有匹配才准备新草稿。

### 4. 准备草稿

使用 `assets/reflection_draft_template.md`，最小内容：

```markdown
# 把未验证结果误报为验证通过

**信号**：测试退出码为 0，但没有解析输出，也没有独立期望。

**事故**：只记录“命令成功”，随后用户复现了原问题。

**根因**：把进程退出当成业务结果。

**红线**：先解析结果再宣称通过。

**检查**：运行独立断言，核对退出码和解析值；再放入坏值确认检查变红。

*变体*：
- YYYY-MM-DD：首次证据（独立断言在坏值下见红）
```

### 5. 受控写入并复验

```bash
python scripts/sediment.py create --casebook "$TEST_BOOK" \
  --draft "<草稿.md>" --origin execution_failure --dedup-checked

python scripts/check_casebook.py --casebook "$TEST_BOOK" --mode auto
```

只有 JSON `ok=true` 才算写入成功。后续同根因的新证据使用：

```bash
python scripts/sediment.py append --casebook "$TEST_BOOK" \
  C-xxx --note "YYYY-MM-DD：另一项目只看了退出码"
```

不再使用 D- 草稿、三次命中、自动 promote/discard 或健康行 X/Y/Z。

## 最小完成示例

用户说：

> 测试全绿了，帮我收尾。

不要直接回“已完成”。先做：

1. 检查测试是否在坏输入下也会红；没做过反向验证就先补。
2. 执行事件捕获与 B 收尾三问，判断是否有值得复用的新知识、旧知识修正或稳定方法。
3. 值得记时先查重并读详情，再通过 `sediment.py` 写入测试库；不值得记就写“本次无需沉淀”。
4. 完成回复写明真实命令、退出码、解析结果、最终产物检查和无法验证的缺口。
5. 写入后运行账目检查；失败时一行披露，不手工改索引补救。
