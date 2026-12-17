# CLAUDE.md — wechat-sim 接手须知

微信 OCR 自动化（加星、审计、删除不可达好友、群发收藏）。完整开发史与历次运行记录见 [agent.md](agent.md)（很长，按需查阅）；运行结果见 [result.md](result.md)。

## 1. 仓库内容约定：哪些能提交

`.gitignore` 规定：`p1_live/` 下**只跟踪 `*.py` 和 `templates/`**。截图证据、账本 sqlite、远端日志、运行报告都含联系人姓名/微信号，只留本地。

提交时：
- 只 `git add p1_live/*.py`（如有模板变动再加 `p1_live/templates/`），不要 `git add -A`。
- 根目录的 `*.log`（`audit_starred_* / delete_unreachable_* / send_nonstarred_* / star_v1_*`）和 `supervise.jsonl` 是运行日志，**不提交**。
- `xixi` 是凭据/会话文件，已忽略，绝不提交。
- 提交前先 grep 一遍新增的 `.py` 有没有硬编码联系人姓名或微信号，有就挪到本地被忽略的文件里。
- 只在用户要求时提交/推送；远端 `origin = git@github.com:gaozhi-ustc/wechat-sim.git`，分支 `main`。

## 2. 禁发名单（do-not-send）

- 用户的永久指令：名单里的人**任何活动都不能发消息**。
- 代码 `p1_live/do_not_send.py` 已提交，名单数据在 **`p1_live/do_not_send.json`**（git 忽略，只在本地）。格式：`[["weixin_id", "显示名"], ...]`。
- JSON 缺失或为空时 `do_not_send.py` 在 import 时直接报错，所有发送路径都跑不起来（故意的安全设计）。从 GitHub 新 clone 或换机器时，必须先从本机拷贝这个 JSON，不要为了让程序跑起来就去掉这个检查。
- 检查点：`batch_v2.process`（资料页 OCR 后，结果为 `EXCLUDED_DO_NOT_SEND`）和 `ocr_mvp_v1.Ledger.put(..., 'PREPARED')`（每次点 Send 前）。新写的发送脚本必须走这两处之一。
- 用户要增减名单时，只改 JSON。
- **部署注意**：`~/wechat_batch/p1_live/do_not_send.py` 目前还是旧版（名单硬编码），能正常工作。下次把仓库代码同步到 `~/wechat_batch/p1_live/` 时，要把 `do_not_send.json` 一起拷过去，否则发送脚本 import 失败。

## 2.5 群发收藏到聊天群（send_groups.py，2026-10-31 新增）

用途：把**当前最新的收藏**（Favorites 第一张）推进所有**成员数 ≥ 20** 的聊天群，排除群名含 `科大` / `65周年` 的群；服务号/公众号（Official/Service Accounts）忽略。

- 脚本 `p1_live/send_groups.py`，**默认 dry run**，必须显式 `--send` 才真发。
- 三种模式：
  - 全量枚举 `--send`：逐个打开 Chats 列表里的会话，用标题末尾的 `(N)` 取成员数；`Minimized Groups` 子列表也会进去枚举。
  - 定向 `--only names.txt`：每行一个群名，可写 `群名<TAB>成员数`；用 Chats 搜索框（GTK 剪贴板 + Ctrl+V 支持中文）定位。
  - 名单 `--roster groups_roster.json`：按已知群名单逐个搜索发送，最快；接受少量漏发。
- 本地文件（git 忽略、含群名，**不要提交**）：
  - `p1_live/sent_groups.json`：本 campaign 已成功发送的群（name/members/request/at）。同一活动（REQUEST_ID 相同）再跑时会**按行名模糊匹配直接跳过**，不再打开。
  - `p1_live/groups_roster.json`：已知 20+ 人群名单（name/members），下次活动可直接 `--roster` 用它。
- 每次发送前四道校验：行名↔聊天标题一致、信息面板确认是群、面板头 `Send favorites to "<群名>"` 绑定、面板第一张收藏标题与 campaign 一致；全过才点 Send。账本 `PREPARED→DISPATCHING→SEND_CLICKED`，同一活动不重复发。
- 现场注意：微信通知窗口（WeChatAppEx 进程）会抢焦点，脚本用 X11 `XSetInputFocus` 抢回；Chats 列表随新消息不断重排，点击前会二次核对行名，点偏时以**实际打开的会话标题**为准（不会发错群）。
- **群名以聊天标题为准**：若发现名录里的群名与实际标题不一致（改名、被截断），自动改写 `groups_roster.json` 的 `name` 字段并记 `roster_renamed` 事件；仅当两者互为子串（确属同一个群）时才改，子串搜索命中别的群则不动。
- 已知限制：群标题的 `(N)` 偶发 OCR 读不到（用 roster 里的成员数兜底，否则记为 `NOT_A_GROUP`/`TITLE_TRUNCATED` 并在 groups.jsonl 里可见）；全名搜索偶尔不命中，会退化为子串搜索。

### 2.5.1 链接 + 文字必须成对发送（用户规则 2026-11-12）

如果一次活动既要发链接又要发一段文字，**必须在同一个群里发完链接后立刻发文字**，再切下一个群。
不要"先跑一遍所有群发链接，再跑一遍所有群发文字"——两条消息会相隔几十分钟甚至几小时，群成员看到的上下文是断的。

已实现（2026-11-12）：`send_groups.py --text-file FILE`（或 `--text "…"`）。点完 Send 退出面板后，在**同一个聊天**里点输入框、清空残留、粘贴文字、核对输入框、回车、再核对消息出现在聊天中（`text_sent` 事件，`verified` 字段）。文字失败不影响该群已发出的链接（只记 `text_not_filled`/`text_error`，不中断）。
2026-11-12 那次因为先发完 59 个群的链接再统一发文字，被用户指出不连贯；那次 59 个群里有 31 个第二遍连群都没打开（`CHAT_NOT_OPENED`），进一步说明成对发送更可靠。

## 2.6 运行环境变量（2026-11-01 实测，代码默认值已全部失效）

代码里的默认路径指向 `/home/gaozhi/fav_forward_20261010/upgrade_20261010T1529/`，**该目录已不存在**。现在跑任何脚本都必须显式给全这四个变量（缺 `WX_SITE` 会 `ModuleNotFoundError: numpy/cv2`，缺 `WX_LOCK` 会 `FileNotFoundError`）：

```
WX_SITE=/home/gaozhi/wechat_batch/ocr_site_20261013T1355      # cv2/numpy/onnxruntime/rapidocr 都在这里
WX_ACCOUNT=assfox
WX_LEDGER=/home/gaozhi/wechat_batch/ledger_assfox.sqlite3     # 真实账本（含 campaigns 表）；p1_live 下那几个是历史账
WX_LOCK=/home/gaozhi/wechat_batch/controller.lock
```

完整示例（定向发一个群，先 dry run 再真发）：

```bash
cd p1_live
ENV="WX_SITE=/home/gaozhi/wechat_batch/ocr_site_20261013T1355 WX_ACCOUNT=assfox \
WX_LEDGER=/home/gaozhi/wechat_batch/ledger_assfox.sqlite3 WX_LOCK=/home/gaozhi/wechat_batch/controller.lock"
printf '群名\n' > only_x.txt            # p1_live/*.txt 已被忽略
env $ENV python3 -I send_groups.py --no-send --only only_x.txt
env $ENV python3 -I send_groups.py --send    --only only_x.txt
```

注意：`python3 -I` 会屏蔽 user site-packages，所以 `WX_SITE` 不是可选项——numpy/cv2 只有这个目录里有。查某个活动发过哪些群，去 `~/wechat_batch/ledger_assfox.sqlite3` 的 `ops`（`op_key LIKE '%|group:%'`）和 `campaigns` 表，不要看 `p1_live/*.sqlite3`。

## 2.7 每日公众号巡检（oa_watch.py，2026-12-01 新增）

用户指令：每天 17:00 看公众号 `心术通识AI Lab`（2026-12-05 由 `高志创业笔记` 更名，用户确认以后搜新名，其余流程不变），若有**新文章**（不在收藏夹里；贴图不算）就把最新那篇加入收藏夹，再发给所有记录的群（只发链接）。
- **2026-12-06 起改为**：收藏后发给**所有星标好友**，不再发群。`oa_watch` 调 `starred_supervise.py`（`send_starred.py --send` 守护版：from-top 起、断了 `--from-current` 续跑、240 s 无进展杀掉重来、自动关"退出登录？"框，约 2.5 小时；状态行在 `evidence/oa_watch_starred_*.jsonl`）。`WX_OA_TARGET=starred` 选星标发送。
- **2026-12-07 起改回只发群**（用户："正常任务不需要发星标好友，只需要发群"），默认 `WX_OA_TARGET=groups`。**当天的跟随文字**：放 `p1_live/oa_text_YYYYMMDD.txt`（已忽略），当天文件存在时每个群链接后立刻发这段文字（含 `--retry`/RESEND）；过了那天自动失效。`oa_watch` 全程持有 `~/wechat_batch/oa_watch.lock`，所以 17:10–17:50 的 `--retry` 在星标发送进行中会直接退出。公众号名比对把 OCR 的 `Al`/`AI` 视为相同（12-06 17:00 曾因此 STOP、17:10 重试才过）。

- crontab（`crontab -l`）：`0 17 * * *` 跑 `p1_live/oa_watch.py`，环境变量同 2.6 + `DISPLAY=:1`，输出追加到 `~/wechat_batch/oa_watch_cron.log`；每次结果另记一行 `p1_live/evidence/oa_watch.jsonl`（outcome = `NO_NEW` / `FAVORITED` / `STOP`）。
- 流程：收藏页读可见标题 + 账本 `campaigns.title` 作为"已收藏"集合 → Chats 搜索公众号 → `Official Accounts` 结果 → 公众号会话窗 → 右上角头像图标 → 内置浏览器打开主页 → **文章** tab（不含贴图）→ 点最新一篇 → 从文章页读完整标题。已收藏则关窗结束；否则文章页 `Ctrl+D`（菜单 Favorites）→ 关窗 → 回收藏页核对第一张就是这篇（不符就 STOP，不发）→ `send_groups.py --send --roster roster_1119.json`。
- 公众号会话窗里的推送列表**不全**（只到 11/22），必须走主页的 文章 tab。
- 可调：`WX_OA_NAME`、`WX_OA_ROSTER`、`WX_OA_TEXT_FILE`（给了就每群链接后跟一段文字）。`--check-only` 只检查不收藏不发送。
- 拿 `WX_LOCK`：17 点若有别的批量任务在跑，本次记 STOP。
- **重试**（2026-12-03 起）：crontab 另有 `10,20,30,40,50 17 * * *` 跑 `oa_watch.py --retry`。按 `oa_watch.jsonl` 里**当天**的记录判断：已 `NO_NEW` 或 `FAVORITED`/`RESEND` 且 `send_rc==0` → 立即退出；当天收藏了但群发没成功 → 只重跑 `send_groups`（记 `RESEND`，账本按 campaign 去重）；否则（STOP：微信没开/掉线/锁被占/OCR 失败）→ 整个流程再跑一次。手动跑的全流程也算当天完成；`--check-only` 记录不算。
- 2026-12-01 实测 `--check-only`（含 cron 式最小环境）正确读到最新文章 `【高通NPU01】…` 并判为 `NO_NEW`。2026-12-01 17:25 首次在真实新文章上跑通收藏 + 群发（见第 4 节同日记录）。

## 3. GitHub SSH 走 443 端口

本机网络连 `github.com:22` 能建 TCP，但 SSH 握手一直卡住（`git push` 无输出挂起）。已在 `~/.ssh/config` 配好（2026-10-31）：

```
Host github.com
    HostName ssh.github.com
    Port 443
    User git
    HostKeyAlias github.com
```

- `HostKeyAlias github.com` 让 ssh 复用 `known_hosts` 里已有的 github.com 主机密钥，不用另加信任。
- 验证：`ssh -T git@github.com` 显示 `Hi gaozhi-ustc! ...` 即正常（返回码 1 是 GitHub 不给 shell 的正常结果）。
- 配好后正常 `git push origin main` 即可，remote 不用改。
- 如果配置丢失又卡住，临时绕过办法：
  `GIT_SSH_COMMAND='ssh -o HostKeyAlias=github.com -p 443' git push ssh://git@ssh.github.com:443/gaozhi-ustc/wechat-sim.git main`

## 5. 与 LLM 交互的约定（用户规则 2026-11-01）

- **非必要不带图片请求 LLM 端点**：截图/证据图只在确实需要“看图判断”时才附上；能从 OCR 文本、`events.jsonl` / `groups.jsonl` / `result.json`、日志、代码推断出来的，一律不要带图。
- 单次请求最多 16 张图；确实需要更多就拆成多次请求。
- 纯命令/文本类操作（`git add/commit/push`、`grep`、`ls`、编译、读代码、看日志）**不需要也不应该**带图片。
- 需要看图时优先裁切到相关区域、必要时先降分辨率，避免整屏大图。

## 4. 操作记录

- 2026-10-30：提交 `121a940`。新增 `star_v1 / star_apply / audit_starred / chatlist_scan / delete_unreachable / delete_by_id / notice_ids / send_starred / send_nonstarred / do_not_send`，并更新了 `batch_v2 / ocr_mvp_v1 / supervise`。同时把禁发名单从代码挪到本地 JSON。推送时遇到 22 端口卡住，改走 443 成功。
- 2026-10-31：配置 `~/.ssh/config`（见第 3 节），`ssh -T` 和 `git fetch` 验证通过。
- 2026-10-31：新增 `p1_live/send_groups.py`（群发收藏到 20+ 人群，排除含 `科大`/`65周年` 的群）。首次 campaign `fav_assfox_20261031T182950`（收藏 `【SDD系列06】老板的终极梦想，让业务参与开发！`），全量枚举 + 定向补发 + 名单复查共发送 40 个群；本地生成 `sent_groups.json` / `groups_roster.json` 供下次模糊搜索复用。
- 2026-11-01：用户发布新收藏 `【SDD系列07】代码都让AI开发了，人类做什么？`（campaign `fav_assfox_20261101T004150`），再次全量扫描（954 个不同会话，扫描到滚动上限后改用 `--roster` 补齐）并发送 45 个群；新发现 6 个之前没发过的群（杭州六小龙丨创新生态 455、2018湖北网商大会 344、第十八届中国工业论坛1 192、元界财经AI+群 153、2025&2026年-燕园叶话-线下参会群 44 等）；`groups_roster.json` 去重后 45 个群。按规则排除 6 个含 `科大`/`65周年` 的群。
- 2026-11-01：提交 `a3e89ec` 并推送 `p1_live/send_groups.py`（群发收藏到 20+ 人群，含 `--only` / `--roster` 搜索模式与本地已发记录）。同日修掉 3 个漏发缺陷（点开后旧标题误读、面板切换晚导致放弃、失败仍登记已访问）并补齐 `016`/`037` 两个 AI 区块链群；本活动累计 48 个群。
- 2026-11-01：新收藏 `【SDD系列08】AI开发的业务系统能不能打？新系统的真正大考！`（campaign `fav_assfox_20261101T155714`）。15:57 全量枚举发 22 群（15:50/15:57 两次均因窗口几何/`chats_top` 未就绪提前中止，15:57 这次仍有 22 群成功），16:33 再全量枚举发 32 群，17:13 roster 补发 3 群 → 累计 **57 群**。
  - 17:13 轮报的两个 `SEARCH_FAILED` 中，`算力百科IDeepSeek前瞻12群` 其实本活动早已 `SEND_CLICKED`（16:14，账本可查），属于本地 `sent_groups.json` 漏记导致的重复搜索；真正没发出去的只有 `AI之光4群+`（搜索命中了 `A之光群计(361)`，行名不符）。
  - 教训：`sent_groups.json` 可能与账本不同步（`record_sent` 只在 `members` 非空时补登），核对“本活动发了哪些群”**以 `~/wechat_batch/ledger_assfox.sqlite3` 为准**。
- 2026-11-01 22:05：定向新增群 `模型训练小组`（57 人）。先 `--no-send` 校验通过（四道校验全过、收藏标题 ratio 1.0），再 `--send` 发送成功，账本 `SEND_CLICKED`。`groups_roster.json` 增至 56 个群，`sent_groups.json` 已按账本回填至 146 条（三个 campaign 逐一对齐 40/48/58）。同日确认并记录第 2.6 节的环境变量（原默认路径已失效）。
- 2026-11-02 18:43：新收藏 `【SDD系列09】文档就是生产力！《文档驱动开发操作实践》`（campaign `fav_assfox_20261102T184343`）。用 `--roster all_recorded_groups.json`（roster 56 群 ∪ sent_groups 去重后仍是 56 群）跑全量定向，**56/56 群全部 `SEND_CLICKED`**，用时 1118s。
  - 唯一漏发是 roster 里的旧名 `算力百科IDeepSeek前瞻12群`：真实群名是 `算力百科|DeepSeek前瞻12群(440)`（早先 OCR 丢了 `|`），全名搜不到、子串 `算力百科` 才命中。已用 `--only`（先 `--no-send` 验证）补发成功，roster 里的错名已改成真名。
  - 经验：`SEARCH_FAILED` 且搜索结果里有近似名时，先用 `--no-send --only` 试更短的子串查询，确认打开的是同一个群再 `--send`；`groups_roster.json` 的群名应以实际聊天标题为准（含 `|`、`@` 等符号）。

- 2026-11-03：给**所有非星标好友**发送 `【SDD系列09】`（campaign `fav_assfox_20261102T184343`，与群发同一活动，账本里 `|wxid:` 与 `|group:` 键并存）。
  - 用户确认口径：**以 `ledger_star_assfox.sqlite3` 为准**判断"星标"（账本 679 条 STARRED，微信 Starred 分区当时只显示 77 人），这 500+ 人一律跳过。`send_nonstarred.py` 的 `exclude_recipient` 就是这个口径，不要改成按微信 UI 判断。
  - 14:15 从顶部全量扫（`--from-top`）：第 1 轮 2338 人、发 1768，因"连续两次 pre-send 失败"停；第 2 轮 `--from-current` 续跑到列表底部（`scroll_no_change`）再发 352 → **本活动好友共 2121 人 `SEND_CLICKED`**（+ 56 群）。
  - 送达：2084 `DELIVERED` / 20 `SEND_FAILED`（红 !）/ 15 `UNREACHABLE`（需朋友验证，明细在 `evidence/unreachable_20261103.jsonl`）/ 1 `UNCERTAIN`。
  - 未发：37 个 `SKIPPED_PRE_SEND`（校验不过，宁可不发）、14 个 `SKIPPED_UNREADABLE_NAME`（emoji/符号名）、5 `EXCLUDED_UNAVAILABLE`、2 `EXCLUDED_NOT_ORDINARY`、2 禁发名单、1 自己。顶部到底部共 2706 行被处理，与 header 计数 2712 差 6 行（页面边缘的 partial row）。
  - **为跑通修了 3 个真 bug**（都是 `batch_v2.py`，会影响所有批量发送）：
    1. `perceive_page` 把 `Starred` 分区标题当成联系人行 → 点击只展开分组、`row_to_profile` 超时崩溃；现按名字过滤 `starred/tarred`；
    2. `run()` 从顶部起跑时，跳过首页开头"无名字"的行（OCR 漏读的分区标题）；
    3. `sent_folded()` 用 `k.split('|wxid:',1)[1]`，同一 REQUEST_ID 里有 `|group:` 键时抛 `IndexError` —— 群发后再给好友发会当场崩；现只查 `op_key LIKE '%|wxid:%'`。`notice_ids.py` 同样问题已一并修。
  - `send_nonstarred.py` 新增 `--from-top`（全量从顶部扫）；`--from-current` 仍是续跑模式。
  - 长跑用 `/tmp/wx_nonstarred_supervisor.py <start_epoch> <max_attempts> <log>`：到点开跑，Stop 后用 `--from-current --ordinal-base N` 续跑，连续 3 轮零发送则退出。注意它的"完成"判断依赖 `tail.complete`，`--from-current` 模式下 occurrences 不等于 header_count，会误判为未完成（本次第 3–5 轮空转后自行退出，无副作用）。

- 2026-11-03 19:00：用户要求把这篇收藏（`【SDD系列09】`，campaign `fav_assfox_20261102T184343`）再发到所有群聊。
  - 先跑了一次全量枚举（`--send` 无 `--roster`），处理到 167 个会话时用户叫停（`pkill -f send_groups.py`）；这 167 个基本都是 `ALREADY_*`/`NOT_A_GROUP`，但**在被停之前已顺带发出 1 个新群 `2026智源大会参会者群29`（190 人，18:58）**。
  - 用户点名要补的"包含 智源大会 的三个群"（已确认都 >20 人），用搜索框枚举确认全名后定向补发：
    `2026智源大会参会者群29`(190)、`2025智源大会参会者群18`(158)、`2025智源大会智慧医疗交流群`(196) —— 全部 `SEND_CLICKED`。
  - 本活动群数：**59 个唯一群**（账本 op_key 有 60 条，因为同一个群被 OCR 读成 `A 开放计算中国社区` / `A开放计算中国社区` 两种写法）。
  - **修掉一个重复发送漏洞**：`send_groups` 的账本去重只用精确 `op_key`，群名带不带空格就会当成两个群。今天 `A 开放计算中国社区` 就因此被重复发了一次。新增 `campaign_group_state()`：按 `canon(群名)` 建本活动已发索引，精确键未命中时用它兜底（已验证 `A开放计算中国社区` 现在报 `ALREADY_SEND_CLICKED` 而不再重发）。
  - 另：`sent_groups.json` 里 3 条 `backfilled from ledger` 的占位记录与真实记录 canon 重复，已清理（205→202 条）；`groups_roster.json` 现 59 个群，三个智源群已入库。

- 2026-11-04 03:59：群补发复查结论 —— `非凡挚友群`（聊天窗显示"你被'吴畏'移出群聊"、底部横幅 Unable to send message in an exited group chat）和 `算力百科|DeepSeek前瞻12群`（搜索索引已不再返回该群，与被移出/解散吻合）**都已无法发送**；`AI应用实训课-学习答疑服务群` 只剩 9 人。三个群已从 `groups_roster.json` 移除（56 群），`sent_groups.json` 历史记录保留。`fav_assfox_20261103T234048`（SDD大结局）最终：56 群 + 524 位星标好友；星标发送被用户叫停，未收到的约 159 人多为 SKIPPED_PRE_SEND/EXCLUDED_UNAVAILABLE/不在通讯录。

- 2026-11-17 20:37 → 11-18 00:39：从当前位置（上次停下的那位好友之后）给所有好友续发 `寒武纪在VLA训练上是否能打？黑客松上见真章！`（campaign `fav_assfox_20261117T174341`），用 `WX_START_MODE=from-current python3 /tmp/wx_send_all.py <log>`（batch_v2 全员、自动重启）。
  - 本活动账本 **2670 人 `SEND_CLICKED`**（星标 566 + 非星标 2104），14 `UNCERTAIN`，无重复 wxid。走到列表底部（`scroll_no_change`）结束。
  - Contacts 列表结构：顶部 Starred 分区按字母列出全部星标好友，下面 A–Z 段**不再重复星标好友**——所以"从头走一遍"自然是先星标、后非星标，不用分两轮。
  - 起点那位好友两次 `SKIPPED_PRE_SEND`，未发。最后一轮另有 37 `SKIPPED_PRE_SEND`、11 名字不可读、5 不可用、2 非普通、1 禁发名单、1 自己。
  - 修 `batch_v2.finish_batch`：被 Stop 打断的那一行没有 `outcome` 会抛 `KeyError` → 不写 result.json → 守护脚本误记"0 行"（连续 5 次会提前退出）；现记为 `INTERRUPTED`。
  - 偶发：起步时点收藏图标没生效（界面停在聊天页）→ `favorites view not at default/top`，重试即恢复。
  - 坑：`pkill -f wx_send_all.py` / `pgrep -f "batch_v2.py --send"` 会匹配到执行它的 bash 自身（命令行含同一字符串），把自己的 shell 杀掉；用 `pgrep -f '^python3.*batch_v2'` 之类锚定。

- 2026-11-18 02:17 → 07:16：重扫全部非星标好友，对 2026-10-01 以来对方主动发过消息的加星（`star_v1.py --star`，守护 `/tmp/wx_star_scan.py 0 <log>`，从顶部起，Starred 分区读到 Unstar 直接跳过约 1.2 s/人，非星标约 7 s/人）。
  - **新加星标 63 人**，星标账本 `p1_live/ledger_star_assfox.sqlite3` 现共 805 条 `STARRED`。1 人 `STAR_UNVERIFIED`（点了 Starred 但核对仍是未星标，未重试）。
  - 绝大多数为 `OWNER_ONLY`（只有自己发过，对方没回）；另有约 27 `SKIPPED_PRE_SEND`、18 `NO_MESSAGES`（本地无聊天记录）。
  - 每次加星后列表重排 → `page overlap not established` → 守护脚本 `--from-current` 续扫，共 22 轮；期间微信主窗口短暂消失一次（窗口重建，id 变为 `0x2800032`），重试即恢复。
  - 走到列表末尾后 `--from-current` 会跳回 Z 段反复重扫（选中行回落），守护脚本"连续 3 次同一行"会退回 `from-top` 重扫几小时 —— 到末尾（数字开头的名字之后只剩不可读名）就手动停掉：`pkill -f '^python3 /tmp/wx_star_scan.py'` 再 `pkill -TERM -f '^python3 -I star_v1.py'`。

- 2026-11-18 16:22 → 20:45：给**所有星标好友**发新收藏 `国产卡H在VLA训练上是否能打？黑客松上见真章！`（昨天寒武纪那篇的脱敏版，campaign `fav_assfox_20261118T162230`），**每人发完链接立刻在同一聊天发文字**（规则 2.5.1）`昨天的文章应厂商要求撤回了，这次是脱敏版的`。
  - 新增：`send_text` 等方法从 `send_groups` 移到 `batch_v2.BatchEngine`，`batch_v2.py` / `send_starred.py` / `send_groups.py` 都支持 `--text "…"` / `--text-file FILE`（文字放 `p1_live/followup_text.txt`，已忽略）。发完文字后用 `text_done` 新帧继续，否则会 `stale frame/epoch`。
  - 守护 `/tmp/wx_send_starred_text.py <log>`（`WX_START_MODE=from-current` 续跑），默认只走 Starred 分区，到 `A` 字母头即结束。
  - 结果：账本 **644 人 `SEND_CLICKED`**，每人文字都 `SENT` 且在聊天里核对到（verified）。第一轮 251 人后微信主窗口消失（被收到托盘），停下等用户恢复，第二轮从断点之后跑完 393 人；第二轮另有 6 个 `SKIPPED_PRE_SEND`（名单见 `evidence/batch_20261118T190950_send/result.json`），未发。

- 2026-11-19 18:02 → 21:12：新收藏 `【怀客松02补水队】重建3D视野！让机器人看得更准`（campaign `fav_assfox_20261119T180210`），先群后星标，每个会话链接后立刻发文字 `这支队伍的解题思路很有创意`。
  - 群：`--roster roster_1119.json`（`groups_roster.json` 68 群 ∪ `sent_groups.json`/`all_recorded_groups.json` 里多出的 5 个，去掉 3 个已确认失效的）+ `--text-file text_1119.txt`。首轮 63/73，`WX_INFO_WAIT=12` 用 `--only` 重试 9 个再补 2 → **65 群**。余下 3 个 `NOT_A_GROUP`、2 个 `INFO_PANEL_UNREAD`（疑已退群）、2 个 `SEARCH_FAILED`（疑改名）。
  - 星标：`/tmp/wx_starred_1119.py`（`wx_send_starred_text.py` 换文字文件/状态路径），群跑完后自动接上。**645 人**链接+文字全部核对到；7 `SKIPPED_PRE_SEND`、1 禁发名单。中途微信主窗口又消失一次，等用户恢复后 `WX_START_MODE=from-current` 续跑。

- 2026-11-21 18:42 → 11-22 05:51：新收藏 `【快客松03牛来队】肉身采集太辛苦？仿真环境不动手也能造出"百变片场"！`（campaign `fav_assfox_20261121T184231`），先群后**全部好友**，每个会话链接后立刻发文字 `仿真系统是通往物理AI的必由之路`。
  - 群：同 11-19 的 `roster_1119.json`，`WX_INFO_WAIT=10`，一轮 **65/73 群**（失败的与 11-19 基本是同一批疑似退群/改名的群）。
  - 好友：`/tmp/wx_all_1121.py`（`wx_send_all.py` 加 `--text-file text_1121.txt`，`rc==0 且有行` 即视为走到底完成），群跑完后自动接上。账本 **2688 人 `SEND_CLICKED`**、无重复 wxid；文字 2683 `SENT`（已核对）+ 5 `UNVERIFIED`（回车已发、聊天里没核对到）。未发：40 `SKIPPED_PRE_SEND`、13 名字不可读、5 不可用、2 禁发名单、2 非普通、1 自己。
  - 中途微信主窗口消失两次（一次需用户从托盘恢复，一次自行恢复），守护脚本 `from-current` 续跑，共 5 轮。

- 2026-11-22：**磁盘满会让星标扫描卡死**。`p1_live/evidence` 截图累积到 21 GB，根分区只剩 1 GB，微信在聊天标题上盖了 "Low Disk Space … Examine / Ignore" 横幅 → 标题 OCR 读错 → `scan_chat ... main not active / transient present` 同一行反复失败（守护脚本第 3 次会退回 from-top 重扫）。删了 3 天前的截图（剩 3.2 GB，空出 21 GB），点 Ignore 关横幅，用 `star_v1.py --resume-from <名字>` 从卡住处续扫。
  - 现已自动清理：`wxio.prune_screenshots()` 在 `batch_v2.finish_batch` / `send_groups.finish_batch` 末尾执行（`star_v1`、`send_starred`、`send_nonstarred`、`delete_unreachable` 都经过它），删除 `evidence/` 下超过 `WX_KEEP_PNG_DAYS`（默认 3）天的 PNG，json/jsonl 不动。
  - 再遇到同一行反复 `main not active` 时，先 OCR 看一眼窗口右上角是否有横幅，再查 `df -h /`。

- 2026-11-22 05:45 → 18:05：重扫全部好友加星（同 11-18 规则，`star_v1 --star`）。**新加星标 29 人**，星标账本现 834 `STARRED`（+1 `STAR_UNVERIFIED` 未变）。期间因磁盘满卡住（见上条）；改用 `/tmp/wx_star_scan2.py`（`WX_START_MODE=from-current WX_RESUME_FROM=<名字>` 首轮走 `--resume-from`）续扫。走到数字开头名字之后只剩不可读名时手动停掉。

- 2026-11-29 15:00 → 11-30 00:05：定时 15:00 给**全部好友**发新收藏 `心术通识邀请您设计Logo：5套创始方案公开投票，也期待您的独家灵感！`（campaign `fav_assfox_20261129T150015`），每人链接后立刻发文字 `请您提出宝贵意见`。
  - 机器重启过，`/tmp` 下的守护脚本全没了：从会话记录重建了 `/tmp/wx_dismiss.sh` 和 `/tmp/wx_all_1129.py`（`wx_send_all.py` + `--text-file text_1129.txt` + 第 2 个参数为开跑时刻 epoch，等到点再起）。
  - 结果：账本 **2689 人 `SEND_CLICKED`**、无重复 wxid；文字 2686 核对到 + 2 `UNVERIFIED` + 1 人只有链接没文字（16:11 点完 Send 后 UI 卡住被守护脚本 stall_kill，账本去重导致续跑不会补文字）。未发：44 `SKIPPED_PRE_SEND`、14 名字不可读、5 不可用、2 禁发名单、2 非普通、1 自己。共 10 轮，走到底（`scroll_no_change`）。

- 2026-11-30 01:10 → 06:46：重扫全部好友加星（同 11-18 规则）。**新加星标 55 人**，星标账本现 889 `STARRED`（+1 `STAR_UNVERIFIED`）。重启后 `/tmp` 被清空，从会话记录重建 `/tmp/wx_star_scan.py`（已合并 scan2 的 `WX_START_MODE` / `WX_RESUME_FROM`）。首轮 `could not establish list top`，重试即过；共 31 轮，末尾在一个乱码名上反复（`stalled_same_row`）时手动停掉。

- 2026-11-30 18:28 → 19:16：新收藏 `【高通NPUO1】千元笔记本怎么跑大模型？用高通NPU试试！`（campaign `fav_assfox_20261130T182835`），只发群，每个群链接后立刻发文字 `从今天开始折腾端侧推理`。`--roster roster_1119.json --text-file text_1130.txt`，`WX_INFO_WAIT=10`。
  - 首轮 30 个群里 29 个 `INFO_PANEL_UNREAD`：微信 18:26 刚重启过，右侧群信息面板整体左移约 7px，`INFO_PANEL` 裁剪框切掉了每行首字母（`roup Name`），群字段永远匹配不上。已把 `send_groups.INFO_PANEL` 从 `(860, 80, 228, 690)` 放宽到 `(846, 80, 242, 690)`，用失败截图复测通过后重跑。
  - 结果：**64 群** `SEND_CLICKED`，文字全部核对到。未发：5 `INFO_PANEL_UNREAD`（驻京办@数字毕业生、奥莱领秀峰会交流群、4.17数据要素大会2群、第十八届中国工业论坛1、西引力A2居民群——历次都失败，疑已退群）、2 `SEARCH_FAILED`（北京通往AGI之路11群、燕园叶话 3.15双龙虾宴-智友团，疑改名）、1 `NOT_A_GROUP`（杭州六小龙重复条目）。
  - 以后群发若大面积 `INFO_PANEL_UNREAD`，先 OCR 失败截图看面板文字首字母是否被切。
  - 19:30 用户指定新群 `H.ai学社`：`--only` 先 `--no-send` 验证（子串 `学社` 命中 `H.ai学社&朋友们交流大群@`，434 人，四道校验全过），再 `--send` + 文字，链接和文字都已核对 → 本活动 **65 群**。已入 `groups_roster.json`（自动）和 `roster_1119.json`（74 群）。

- 2026-12-01：用户要求群 `怀客松具身(技术）沟通` 从群列表删除、**以后不再发送**。已从 `groups_roster.json`（68）和 `roster_1119.json`（73）移除，并在 `do_not_send.json` 追加 `["", "怀客松具身(技术）沟通"]`——`send_groups` 打开群后用标题/行名过 `do_not_send.blocked()`，全量枚举也会记 `EXCLUDED_DO_NOT_SEND` 而不发（括号全/半角都已验证能拦住，同名前缀的 `【选手】旷维杯具身智能-怀客松` 不受影响）。禁发名单里 weixin_id 为空的条目只按名字匹配。

- 2026-12-01 17:00：cron 准点跑 `oa_watch`，`NO_NEW`（当时最新仍是 NPU01）。17:20 手动复查发现新文章 `【高通NPUO2】放弃通用推理框架！手写HMX汇编核榨干45TOPS理论算力！`，用户要求立即发。
  - 第一次全流程 **segfault**：`Watch` 借用 `send_groups.x_activate`，但没设 `XRaiseWindow/XSetInputFocus` 的 ctypes argtypes，`Display*` 被截断成 int。只有主窗口不在前台时才会走到（17:00 那次没触发）。已在 `Watch.__init__` 补上。
  - 收藏成功后 `send_groups` 报 `main geometry not calibrated: (1066, 770) vs (1088, 770)`：开过公众号/浏览器窗口后主窗口变窄。手动 `XResizeWindow` 回 1088×770 后重跑；`oa_watch` 现在 FAVORITED 后先 `fix_size()` 再群发。
  - 结果：campaign `fav_assfox_20261201T172555`，**65/73 群** `SEND_CLICKED`（只发链接）。未发 8 个与 11-30 是同一批（5 `INFO_PANEL_UNREAD`、2 `SEARCH_FAILED`、1 重复条目）。

- 2026-12-02 17:00：cron 读到新文章 `【高通NPU03】SpinQuant旋转削峰保住4-bit智商！`，但 `STOP`：文章页标题被 OCR 切成两个框，`【高通NPU03】` 那个 y 大 1–2px，按 (y, x) 排序后拼成 `SpinQuant…【高通NPU03】`，与卡片标题不符。`oa_watch.ocr()` 改为先按 10px 归行再按 x 排序。另：12-01 17:50 后本机微信被 Mac 登录挤下线，用户 12-02 前已重新登录。
  - 18:24 手动跑全流程（用户要求不 dry run）：收藏 OK（主窗口 1084 宽，`fix_size` 拉回 1088），campaign `fav_assfox_20261202T182457`，首轮 64/73，`AGI智库12群` 偶发 `INFO_PANEL_UNREAD`，`--only` 重试成功 → **65 群**（只发链接）。未发 8 个仍是那批疑似退群/改名的群。

- 2026-12-03 17:00：cron 准点触发但 `STOP: exactly one wechat process required, got []`——微信进程不在（前一晚 22:02 后某时退出），17:00:13 才重新启动，晚了 11 秒；oa_watch 不重试。17:06 手动跑全流程：新文章 `【高通NPU04】吃透Gemma4架构红利！64K超长上下文不崩盘！` 收藏 OK，campaign `fav_assfox_20261203T170706`，**65/73 群**（只发链接），未发 8 个仍是那批。
  - 同日加 17:10–17:50 每 10 分钟 `--retry`（见 2.7）。

- 2026-12-03 19:50：补发 NPU04（campaign `fav_assfox_20261203T170706`）给历次 `SEARCH_FAILED` 的两个群 + 新群：
  - `北京🙂通往AGI之路11群`（194）：真名在"北京"后有 emoji，全名搜不到；roster 改为 `通往AGI之路11群`。
  - `燕园叶话 3.15双龙虾宴-智友团`（36）：搜索结果先出 `燕园叶话315 双龙虾宴讲师团`（9 人），`_search_once` 抢先点了它。现在弱匹配（score<0.85）会多等 3 s；roster 改为 `{"name": "双龙虾宴", "all_matches": true}`（讲师团不足 20 人自动 `BELOW_THRESHOLD`）。
  - 新增 **8 个同名群 `人工智能-从AI走向世界`**（500/102/99/83/59/56/37/36）。`send_groups` 新增 roster 条目 `{"name": N, "all_matches": true}`：搜索 → `View All` → 逐个打开，按 `群名#成员数` 记账本；roster 已改用该条目。
  - **重复发送 1 次**：500 人那个群在 17:07 已按普通群名发过，19:56 又按 `#500` 发了一次。已加防护：同名模式下若本活动已有普通群名的发送记录、且 `groups_roster.json` 记录的人数与之相差 ≤3，视为已发。
  - 结果：本活动 65 + 1 + 1 + 7（新）= **74 群**。

- 2026-12-04 17:00：cron 一次成功——新文章 `【高通NPU05】不烫手、零噪音、撑一天！流式对话写作一口气跑7.3小时！` 收藏 + 群发（campaign `fav_assfox_20261204T170113`，17:01–17:29，73 群）。17:10/17:20 的 `--retry` 因 17:00 那次还在跑拿不到锁记了 STOP（无害），17:30 起判定当天已完成。
  - 同名群只发了 7/8：两个 `人工智能-从AI走向世界` 今天都是 **38 人**（昨天 37/36），`群名#人数` 撞键，第二个被当成已发。修：①同名模式不再用本轮 done_titles 早退；②`#n` 已在账本时看聊天：本活动卡片可见 → 已发；同一进程里发 `#n` 时存了聊天文字指纹，重合度 <0.2 → 另一个同名同人数群，记 `#n#2`…（已存在的 `#n#k` 也逐个比对）；无指纹（另一进程）时只对 <100 人的小群判为不同群；③多轮直到见到的不同群数 = 结果数，或一轮无发送无失败，最多 4 轮。`--no-send` 验证判定正确后补发第 8 个（`#38#2`）→ **74 群**。

- 2026-12-04 19:16 → 21:39：给**所有星标好友**发 NPU05（campaign `fav_assfox_20261204T170113`，与当天群发同一活动），每人链接后立刻发文字 `笔记本推大模型也不烫手`（`/tmp/wx_starred_1204.py`，`send_starred.py --send --text-file text_1204.txt`）。账本 **725 人 `SEND_CLICKED`**，文字 725 条全部核对到；1 `UNCERTAIN`（第 1 轮在点 Send 时被 `context changed before dispatch` 打断，第 2 轮因该条 PREPARED 未决拒跑，第 3 轮记 `ALREADY_UNCERTAIN` 跳过，无文字）。未发：5 `SKIPPED_PRE_SEND`、1 禁发名单。共 3 轮，走到 Starred 分区末尾（`scroll_no_change`）。

- 2026-12-05 17:00：cron 及 17:10–17:50 重试**全部 STOP**（`"Official Accounts" section not shown`）——公众号 `高志创业笔记` 已更名 `心术通识AI Lab`（收藏卡片署名可见），旧名搜不到。`oa_watch` 默认 `WX_OA_NAME` 改为新名（用户确认，其余流程不变）。18:15 手动全流程：新文章 `【高通NPU06】多模态AIPC仅需10W！几千元拿到全离线个人智算站！` 收藏 OK，campaign `fav_assfox_20261205T181600`，**76 群**（只发链接）。同名群 `人工智能-从AI走向世界` 今天 View All 里有 **10 个**（新增 2 个，人数也都变了），一轮全部发到、无重复。未发 7 个：5 `INFO_PANEL_UNREAD`（老一批）、1 `BELOW_THRESHOLD`（讲师团）、1 `ALREADY_VISITED`。

- 2026-12-06 18:34 → 19:37：首次用新流程（`oa_watch` → `starred_supervise`）手动跑：新文章 `重要通知：「高志创业笔记」正式更名为「心术通识AI Lab」，官方Logo正式揭晓！` 收藏 OK，campaign `fav_assfox_20261206T183422`，**724 位星标好友 `SEND_CLICKED`**（只发链接，约 1 小时），无 UNCERTAIN。第 1 轮在第一行 `row_to_profile not ready` 停，守护 `--from-current` 续跑从顶部第一位开始、一轮走到 Starred 末尾。未发：7 `SKIPPED_PRE_SEND`、1 禁发名单。

- 2026-12-07 17:00：`STOP`（文章页 15 s 内没读到标题，页面加载慢），17:10 `--retry` 全流程成功：新文章 `【昇腾系列19】真实任务冷Prefill只有553tok/s？4板斧下去飙到2000+！`，campaign `fav_assfox_20261207T171104`，只发群 + 当天文字 `昇腾系列进入第三阶段——真实任务实测调优。`（`oa_text_20261207.txt`）。75 群链接+文字全部核对到；漏了 `杭州六小龙丨创新生态@`（452）：roster 里两个条目，第一个打开后标题人数没读到记 `NOT_A_GROUP` 却登记了已访问，第二个条目就 `ALREADY_VISITED` 跳过。18:25 `--only` 补发链接+文字 → **76 群**。同名群 10 个全发到。

- 2026-12-07：用户要求群 `Navi的朋友们`（435）移出群发名单、**以后不再发送**。已从 `roster_1119.json`（72）、`groups_roster.json`（68）、`all_recorded_groups.json`（55）移除，并在 `do_not_send.json` 追加 `["", "Navi的朋友们"]`（按名字子串拦截；已验证 `YouNavi-种子用户群` 不受影响）。

- 2026-12-09：`【昇腾系列21】` 只发到 **24 群**：17:10 那次被独立聊天窗（`zZZ`）挡住停下，17:30–17:50 的 RESEND 都报 `main geometry not calibrated: (280, 380)`。用户决定不补发。
- 2026-12-12：17:00–17:40 全部 STOP。17:00 已 Ctrl+D 收藏 `【昇腾系列24】在线不停服转换新模型！自研16芯常驻VMM显存权重守护进程！`，但收藏页第一张卡片只读到摘要行、没读到标题 → 核对不过；之后几次也因此不认"已收藏"、重复按 Ctrl+D（收藏夹里没有出现重复卡片）。17:50 再看已能读到标题（主窗口当时 1080 宽）。`oa_watch` 改为核对第一张收藏时最多重读 4 次（每次把鼠标移开、等 3 s）。手动 `send_groups --roster`（campaign `fav_assfox_20261212T175127`）72 群 + `--only` 补 `AGI智库29群`、`杭州六小龙丨创新生态@`（451，需带人数，标题人数常读不到）→ **74 群**。`跟刘老师一起学习AI` 12-10 起搜不到（疑退群/改名）。roster 去掉重复条目 `杭州六小龙丨创新生态`（每次先打开它记 NOT_A_GROUP 再把 @ 条目当已访问跳过），@ 条目补人数 451 → 71 条。
