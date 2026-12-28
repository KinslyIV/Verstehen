# Verstehen App Guide

## overview

Verstehen is an AI learning application with a persistent knowledge graph. It offers three tutor session kinds and a desktop Code workspace.
- **Teaching (`teach`)**: Starts with the **Prober** (which brackets the learner's floor and ceiling across dependency strands using graded questions and concludes with `probe_done`), then hands off automatically to the **Teacher** (which builds a dependency DAG with `plan_init`, teaches one step at a time, and verifies each step with predictions and checks).
- **Practice (`practice`)**: Runs the **Practitioner**, which poses self-contained problems (`problem`) with committed model solutions, coaches through a thinking dock using a hint ladder (`R0`–`R5`), and records outcomes and verdicts (`conclude`).
- **Chat (`chat`)**: Runs the **Chat agent** for freeform conversation, inspecting prompts, settings, sessions, folders, and the knowledge graph, proposing settings changes that the learner applies or dismisses, and preparing 1-click Launch Cards (`prepare_session`) to start clean Teaching or Practice sessions.

## settings-proposals

The Chat agent never changes a setting itself. With `propose_settings_change` it shows a card of proposed changes; nothing changes unless the learner applies them. It can propose lesson behavior (quizzing, compaction limit, graph settings and graph tools), tools settings (background tool switches, search engine, concurrent worker requests), the Main, Cheap, and Vision model slots, a prompt override's new text or switch, adding, updating, or removing custom math symbols in the Notes symbol picker, and, in the desktop app with MCP Servers enabled, adding an MCP server, editing its command, arguments, or environment, and choosing its tools per agent. Accounts, credentials, search API keys, File access, Sync, background-use consent, the demo browser, other plugins, removing MCP servers, and deleting prompt overrides stay manual.

## sessions-and-navigation

- **New session** opens Chat. Its arrow offers Teaching, Practice, Chat and, on desktop, Code. You can also switch modes on the new session screen. In a folder menu, choose **New session here** and a mode.
- **Search** finds session titles (`Ctrl+Shift+F` or `Cmd+Shift+F`). Arrow keys move between results and Enter opens one. The filter inside Search shows one or more session types. Clear filters to see all types.
- **Pin** in the session menu adds a shortcut on this device and keeps the original folder. **Unpin** removes the shortcut. Searching hides shortcuts to avoid duplicate results.
- **Archive on this device** hides a session from the regular list and hides its pin. It keeps the session in its folder and leaves work running. Expand **Archived** or search by title, then choose **Restore to sidebar** in its menu to bring it back.
- **Folders** are created from the folder-plus button beside Search. Drag to organise or use **Move to folder** on a session. The ellipsis, right-click and long press open row menus.
- **Keyboard shortcuts**:
  - `Ctrl+B` / `Cmd+B`: Toggle the left sidebar.
  - `Ctrl+Shift+F` / `Cmd+Shift+F`: Open sidebar and focus session title search.
  - `Ctrl+K` / `Cmd+K`: Open the model picker menu in the composer.
  - `Shift+Tab`: Cycle Main thinking levels while writing in the lesson composer, question or practice editor.
  - `Ctrl+J` / `Cmd+J`: Toggle the right panel on the **Side chat** tab and focus its input.
  - `Esc` (or Android Back): Close open menus/dialogs; in a session, offer to dismiss an open question, discard an open practice problem, or abort a running turn.

## right-panel-and-side-chat

Use the session header to open a tool directly or toggle the right panel. Available tools depend on the session and device.
- **Plan**: Shows the live lesson dependency graph (`plan_init`) in Teaching sessions, highlighting visited and current nodes. Supports zoom, pan, and fit.
- **Jobs**: Lists running and completed background jobs (`research`, `pdf`, `demo`, `visual`) and active graph extractions for the session, with elapsed time, cost label, and an **End** button to abort a running job.
- **Side chat**: Lets the learner ask clarification questions anchored to any teaching segment or text selection (select tutor or file text → click **Side chat**, up to 4,000 characters) without derailing the main thread. A separate helper answers using the foreground model (with open question answer keys and open problem solutions hidden), and **Send to main** shares exchanges with the main tutor by default. Turning it off keeps new exchanges in the side thread until sharing is enabled again.
- **Files** and **Notes** are available on desktop, including local Code sessions and folder syllabi. In Files, attach a file or folder, then use **Attach** for more. Use the row menu to copy a path, create a note or folder inside a folder, edit Markdown in Notes or detach an owned attachment. The PDF zoom percentage opens display options. Use the folder tree button to browse while reading in a narrow panel.
- **Quoting with Ask**: Selecting tutor or file text also offers **Ask**, which quotes the passage (up to 4,000 characters, at most 5 quotes) into the learner's message, or into the notes of the open question or practice problem.
- **Stats bar**: Shown beneath the composer or dock (`41k / 200k · CLI`). Clicking it opens **Session stats** with last-call context tokens, cache hit rate, subscription/usage totals, and a per-turn breakdown.

## knowledge-graph

Open the knowledge graph from **Knowledge graph** in the left sidebar (`/graph`):
- **Extraction**: Teaching sessions automatically extract propositions and logical implication chains (`premises ⟹ conclusion`) onto the graph once uncovered teacher prose reaches the chunk threshold, using the **Cheap** model slot for the Extractor and Auditor stages. Practice and Chat sessions never run graph extraction. You can also trigger extraction manually from the header coverage ring (**Extract now**) or import markdown/text/PDF notes via **Extract files…**.
- **Canvas & folder filter**: Drag nodes with live physics, search nodes, adjust display/physics sliders under the gear menu, or filter visible clusters by folder using the top-left funnel button (**Show folders**).
- **Chains table & picks**: Click **Chains** on `/graph` (or **Choose from graph** on `/session/new`) to browse propositions grouped by source and folder, reorganize sources, delete nodes/sources, or pick propositions to seed a new Teaching or Practice session with a **Graph context** card.

## syllabus

Open a folder's menu and choose **Syllabus**. Select a block in **Graph** or **List** to see its sources, objectives, linked sessions and concepts.

- **Start Lesson** and **Start Practice** create a new linked session for the whole block and send the opening message automatically. The Teacher or Practice agent can mark the block Done after addressing its objectives. You can also change the status yourself.
- **Learn this** appears beside a partial or missing objective. It immediately starts a linked Teaching session focused on that objective and any necessary prerequisites. The original target survives syllabus edits. Other objectives are background. This session cannot mark the whole block Done.
- The tutor gets linked concepts and reasoning chains from the block and its direct prerequisites, with up to 64 concepts in total. It can use coverage explanations and look up earlier linked work when session tools are enabled. Coverage describes what the graph contains. The tutor uses your actual work to decide where to begin.
- Starting a block marked **Not started** or clicking **Learn this** automatically checks missing or outdated coverage for that block and its direct prerequisites using the Cheap model when its provider allows background use. Reading or continuing an existing session does not run that check. If it fails, you can still study. Use **Check coverage** on the syllabus to retry for the entire course.
- When you or the tutor mark a block **Done**, the app first adds the remaining teaching of its lessons to the graph (if Extraction is on and its provider allows background use), then checks that block's coverage again. This runs in the background, and the syllabus page updates by itself. Other blocks can then show **Outdated**.

## station-practice

Open **Station Practice** in the left sidebar (`/stations`) to practice a lesson plan step by step:
- **Lessons**: Lists the Teaching sessions that have a plan. Choosing one shows its plan steps (stations), each with the ideas it taught, how often each idea was solved in practice, and a status: **Upcoming** (no ideas yet), **Ready**, **In progress**, or **Completed** (every idea solved at least once). Ideas that match no station are under **Not placed**.
- **Practice** / **Practice again**: Starts a Practice session on that station's ideas and sends its opening message at once. **Resume** reopens the newest Practice session started from that station while it is in progress.

## settings-appearance

**Settings → Appearance** (`/settings?section=appearance`):
- **Theme**: Choose **Dark**, **Light**, or **System**.
- **Transcript width**: Desktop slider from `46rem` to `120rem` (in `2rem` steps) or **Full** (default) to cap the reading width of session transcripts.

## settings-models

**Settings → Models** (`/settings?section=models`):
- Configures the three required global model slots:
  - **Main (`strong`)**: Used by Prober, Teacher, Practitioner, Chat agent, and Side chat helper. Overridable per session via the composer model pill (`Ctrl+K`).
  - **Cheap (`cheap`)**: Used by background workers (Researcher, Demo builder, Graph Extractor, Graph Auditor, and automatic session Title generator).
  - **Vision (`vision`)**: Must support image input; used by Visual maker and PDF reader workers.
- Each slot picks an account, model, and optional thinking level (`minimal`, `low`, `medium`, `high`, `xhigh`, `max`). Click **Refresh model lists** to force a catalog refresh across accounts.

## settings-accounts

**Settings → Accounts** (`/settings?section=accounts`):
- **Claude Code**: Uses the locally installed `claude` CLI subscription (`opus`, `sonnet`, `haiku`, `fable`). Shows installation state, binary path, version, and an **Allow background use** toggle (controls whether automatic extraction, compaction, and background jobs may use Claude Code).
- **ChatGPT**: Connects one or more ChatGPT Plus/Pro/Team accounts via OAuth sign-in. Supports **Add account**, **Sign in again**, **Remove**, and an **Allow background use** toggle.
- On a remote/mobile client, Accounts is read-only and managed from the laptop under **Settings → Sync**.

## settings-lesson

**Settings → Lesson** (`/settings?section=lesson`):
- **Quizzing**: Choose **Multiple choice** (`probe` / `quiz` with options and confidence slider), **Free recall** (`recall` / `explain` where the learner types an open explanation graded against the agent's committed answer), or **Both** (arms both tools so the tutor chooses per question).
- **Compaction limit**: Token threshold at which older session history is summarized into a compaction checkpoint (default `150,000`, minimum `32,000`).
- **File access** (desktop/local only): Controls learner-file tools (`read`, `ls`, `find`, `grep`), `pdf` jobs, and `show_image`. By default file access is unrestricted: relative paths (and `~/...`) resolve against the learner's home directory, an omitted `path` defaults to home, and absolute paths outside home are permitted, subject to protected-path checks that always block sensitive locations (such as `~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.claude`, browser profiles, Verstehen/LearnHarness credential files, and `.env` / `.env.*` files). Enabling **Restrict to listed folders** limits access to the explicitly listed allowed folder subtrees (still enforcing protected-path denials); in restricted mode, omitting `path` lists the allowed roots in `ls` and searches across them in `find` and `grep`.

## settings-prompts

**Settings → Prompts** (`/settings?section=prompts`):
- Lists prompt fragments for **Teacher**, **Prober**, **Practice**, **Chat**, **Side Chat**, **Code** (desktop app only), **Extraction**, and **Shared** (showing which agents share each fragment).
- **View default** inspects the shipped markdown. **+ Add override** / **Edit override** saves a custom override file under `<data_dir>/prompts/` and activates its switch in `agent.prompts`. Each row's switch toggles between the override and the shipped default without deleting the file; **Delete override** removes the file and turns the switch off.

## settings-graph

**Settings → Graph** (`/settings?section=graph`):
- **Extraction**: Master toggle (`graph.enabled`) for automatic and manual knowledge-graph extraction.
- **Graph rendering**: Toggles the interactive 2D force-directed canvas on `/graph` (`graph.rendering`); when off, `/graph` shows the summary view and Chains table button.
- **Extraction chunk budget**: Uncovered token threshold (`graph.extraction_chunk_tokens`, default `4096`, minimum `500`) before automatic background extraction triggers at turn settlement.
- **Graph tools**: Toggles (`agent.graph_tools`) whether the Prober and Practitioner receive `list_sessions` and `list_propositions` to inspect the knowledge graph's structure (requires Extraction on). The Chat agent always has its own read-only graph inspection tools (`list_graph_nodes`, `read_graph_node`).

## settings-tools

**Settings → Tools** (`/settings?section=tools`):
- **Background tools**: Four switches (`tools.research`, `tools.demo`, `tools.visual`, `tools.pdf`) controlling which background sub-agent tools are armed. (Prober and Chat agents only use `research` and `pdf`; Practitioner always arms `research` and `pdf`; Teacher uses all enabled tools.)
- **Concurrent worker requests**: Caps parallel model requests across background workers and extraction (`worker_request_concurrency`, empty = default `8`).
- **Research search engine**: Choose **Native** (ChatGPT native web search when Cheap slot is ChatGPT), **Tavily**, or **Brave**, and configure masked Tavily/Brave API keys (or read-only `TAVILY_API_KEY` / `BRAVE_API_KEY` environment keys) with automatic fallback order displayed.
- **Demo browser** (server/non-desktop mode): Configures or downloads the headless Chromium executable used to verify interactive HTML demos. (On desktop, QtWebEngine verifies demos directly.)

## settings-plugins

**Settings → Plugins** (`/settings?section=plugins`, desktop only):
- Discovers plugins placed in `<data_dir>/plugins/<id>/dist/`. Shows each plugin's name, version, status (`disabled`, `activating`, `active`, `invalid`, `failed`), warnings/errors, an enable switch, and a **Settings** button for plugin-contributed settings.
- Active plugins can contribute custom views, sidebar/graph/session top-bar actions, and agent tools/instructions for `prober`, `teacher`, `practice`, and `chat` turns.

## settings-sync-and-connection

- **Settings → Sync** (`/settings?section=sync`, laptop/desktop): Installs or updates a remote `verstehen --server` over SSH (with TOFU `known_hosts` verification), pairs with an existing server, manages the server's ChatGPT accounts via an SSH tunnel and views server Claude Code status, generates 8-character pairing codes for the Android app, and revokes paired devices or disconnects.
- **Settings → Connection** (`/settings?section=connection`, remote/Android client): Shows the paired Tailscale server address (`100.x.y.z:port`), device name, and a **Disconnect** button to revoke the device token and return to `/pair`.

## graph-proposals

Chat can propose adding ideas and chains, editing an idea's name or statement, deleting ideas or chains, and merging duplicates. Read the nodes first, and propose only when the learner asks or agrees. Each card previews the changes and destructive consequences; only selected rows are written on Apply. Added ideas are checked by the usual auditor before preview, and its usage is charged to the Chat session. Chat ideas and chains appear as graph sources, support source folders and deletion, and never enable Chat extraction or coverage. Code agents remain read-only. Settings → Prompts → Extraction edits the whole Lessons, Notes and desktop Code sessions prompts; blank overrides use the shipped defaults, and the auditor stays fixed.
