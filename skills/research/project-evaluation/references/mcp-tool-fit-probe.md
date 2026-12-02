# 第三方 MCP 工具「在本机能不能真发挥价值」的探针

适用：用户问「这个 MCP 工具 / 宿主插件适合我吗」。前三层（传输/格式/跑得起来）见 `project-evaluation` 的 Step 5；本文件补的是**「跑得起来 ≠ 发挥得了价值」**的三层。

## 判据 4：核心价值是否依赖本机没有的平台适配层

**机制**：这类工具的卖点常靠「宿主注入」实现——宿主在每次工具调用前后跑一段脚本（hook），把大输出改道进沙箱、把路由提示注入上下文。实现载体是**按宿主分目录的适配器**（如 `hooks/<host>/pretooluse.mjs`）或一张宿主注册表。

目标宿主不在清单里 → 那部分价值**静默失效**：工具能连、能调工具，但只拿到打折后的收益（宣传数字往往正是 hook 生效时的口径）。

### 探针

```bash
# 1) 适配器清单：目标宿主在不在里面
ls hooks/ 2>/dev/null                       # 或搜 cli 里的宿主分发表
grep -rniE "claude-code|gemini|cursor|codex|opencode" src/cli.ts | head

# 2) 目标宿主的 hook 语义，本机是否支持？
grep -n "hook_event_name\|tool_input\|hookSpecificOutput\|additionalContext" \
    ~/.hermes/hermes-agent/agent/shell_hooks.py | head
```

### 关键区分

| 情况 | 结论 |
|:--|:--|
| 工具用**标准 stdin JSON 协议**（`{hook_event_name, tool_name, tool_input, session_id, cwd}`） | 本机有同形状的 hook 管线 → **可适配**，工作量 = 写一个方言转接 |
| 工具用**宿主专有字段**（`hookSpecificOutput` / `additionalContext` / `permissionDecision`） | 本机解析器不认这些键 → 路由提示**收不到**，价值打折 |
| 工具只给别的宿主带适配器 | 该卖点在本机**无效**，必须在结论里单列 |

Hermes 的 hook 管线形状与 Claude Code 接近（都是 `{hook_event_name, tool_name, tool_input, ...}` 走 stdin），但**响应解析器只认顶层 `action`/`decision` 字段**——所以一个返回 `hookSpecificOutput.additionalContext` 的 hook 适配过来后，注入内容会丢。这是最容易误判「适配很简单」的点。

## 判据 5：成本按本机实际机制算

工具宣传的 token 节省，多是「hook 生效时」的实测口径。分开算两笔：

```bash
# 本机侧：MCP 工具的 schema 实际进不进 prompt？
grep -n "mcp-\|is_deferrable_tool_name" ~/.hermes/hermes-agent/tools/tool_search.py | head
```

- MCP 工具集（`mcp-<server>`）**默认进延迟目录** → 完整 schema 不常驻 prompt，只在调用时按需加载。
- 常驻成本 = 工具名 + 描述 + 参数摘要 + 目录列表行。
- 所以「这个工具带 11 个工具 / 30 KB schema」在本机**不等于** 30 KB 常驻——用本机实际机制算，别直接引用工具的宣传。
- 反过来也要算它**引入**的量：每个工具的描述与参数都要占 token，且延迟目录行数增长会挤占目录预算。

## 判据 6：安装副作用面

沙盒装完看它往本机 HOME 写了什么：

```bash
# 装前/装后 HOME 顶层差异
ls -a ~ > /tmp/before.txt && npm install --global --prefix <scratch>/ng <pkg> && ls -a ~ > /tmp/after.txt
diff /tmp/before.txt /tmp/after.txt
```

常见副作用：给**另一家宿主**用的配置目录/插件缓存/状态文件（本机不用那家宿主 → 纯垃圾）。

**能不能改数据目录**：看它认不认环境变量或 CLI flag 指向数据根（如 `XXX_DIR` / `--data-dir`）。认 → 装时指到沙盒，卸载时连目录一起删；不认 → 装完手工清，并在结论里把「卸载残留」写成一条风险。

## 判据 7：许可与维护信号

```bash
# 许可证：是否 OSI 认
curl -sL "https://api.github.com/repos/<owner>/<repo>" | python3 -c \
  "import sys,json;d=json.load(sys.stdin);print(d.get('license',{}).get('spdx_id'),d.get('license',{}).get('name'))"

# 维护：近 N 次提交的自动化比例（发布机器人占多数 = 人力投入少）
curl -sL "https://api.github.com/repos/<owner>/<repo>/commits?per_page=100" | python3 -c "
import sys,json,collections
d=json.load(sys.stdin)
c=collections.Counter(('bot' if 'bot' in (x.get('author') or {}).get('login','').lower() else 'human') for x in d)
print(c)"

# 本机形态的诉求在上游有没有人提
curl -sL "https://api.github.com/search/issues?q=repo:<owner>/<repo>+<目标形态关键词>" | python3 -c \
  "import sys,json;print(json.load(sys.stdin).get('total_count'))"
```

判读：

| 信号 | 含义 |
|:--|:--|
| `Elastic-2.0` / `BUSL-1.1` / `SSPL-1.0` | **不是 OSI 开源** → 不能当作可自由再分发的依赖；自用可以，但企业/对外分发要先看条款 |
| 近 100 次提交里 bot 占绝大多数 | 真实开发投入集中在少数几次 → 依赖它要按「单人项目」看待 |
| 上游 issue 里本机形态的请求数 = 0 | 上游没有适配意愿 → 别指望后续版本自然支持 |

## 结论写法（避免两个失真）

1. **别把「能跑」说成「能用」**：把价值主张拆成两栏——「有载体（能跑）」与「无载体（本机失效）」，分别标注。
2. **别把未测的当测过的**：每条判据标「已实测（附输出）」或「⚠️ 未验证（读文档/读源码判断）」。装机侧的判据（4/5/6/7）没实跑就明说。