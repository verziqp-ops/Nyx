# Nyx fork · Windows preview

Use the original build steps in README. The fork has no binary distribution step.
The Windows workflow compiles the Rust launcher and runs installer/build.ps1 on a temporary runner.
No weights, inference tools or chess executables are bundled.

## Input and privacy

Open `/settings` and scroll to Input, Target and Vision. Choices apply to the next run and reset when the bar exits.
Select an existing document window before returning to a game. The bar keeps the selection in memory.
The default Independent mode pins one process, thread and window. A changed handle, moved window, ambiguous
field or unsupported shortcut may refuse an action. Whole display changes what the model sees, not the input lock.
Shared permits foreground interaction. Original uses the upstream foreground/background environment.
F12, double Escape and the Stop button remain available. Do not use automation on games that disallow it.

Independent input uses posted Windows messages and supported UI Automation patterns. Raw input, custom GPU
surfaces, protected windows, inaccessible controls and minimized windows may not work. Windows may activate
an app in response to a message. PrintWindow can block inside a slow app. There is no second Windows seat.
If a window frame cannot be read, the agent should pause visual input and keep voice available.
Explicit desktop or region captures can include other apps. Screenshots are separate PNG files.

Live mode still uses the configured cloud model. Dictate only intended material. Speakers are not authenticated.
The launcher disables replay recordings and raw launcher logs by default. NYX_DIAGNOSTICS=1 opts in and may
save screen content, prompts and transcripts. Do not enable it with private material.

## Ideas and documents

Ask to start a project, dictate ideas, correct entries, then ask for a prompt, specification, bug list or plan.
Look for the Ideas indicator. Stop dictation explicitly or end the voice run.
The SQLite project store and generated files are in Desktop/Nyx. NYX_DOCUMENTS overrides this with an existing
folder. The database is authoritative. Editing the TXT mirror outside Nyx does not update project entries.
Export creates a new file. Revisions reject stale edits. Review generated documents before using them.
Selection and verified draft use accessible controls. Draft requires an empty, named Edit and never sends Enter.
Image insertion requires explicit copying and a native empty RichEdit supporting DIB paste. Check the result.

## Optional local tools

NYX_LOCAL=1 enables one advisory review per task. Place a compatible llama.cpp distribution and official
Qwen GGUF assets under the following paths before starting the bar.

- E:/Nyx/AI/runtime/llama-mtmd-cli.exe
- E:/Nyx/AI/models/Qwen3VL-4B-Instruct-Q4_K_M.gguf
- E:/Nyx/AI/models/mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf

The helper does not download files. Its cache and working files use E:/Nyx/AI. The process exits after
each request. The 2048-token context and eight GPU layers are initial settings pending hardware profiling.
Keep the model runtime directory writable only by trusted users.

NYX_STOCKFISH selects an absolute path to a separately installed trusted Stockfish executable.
The game worker needs an initial labelled grid from Live. It reuses the built-in lattice detector and learns
tile appearance from that frame. Unknown tiles, ambiguity, changing window geometry or an unconfirmed move
can require recalibration. Chess needs an updated FEN after the opponent moves. Minesweeper reports uncertain
risks without clicking. Use only supported single-player sessions.

## Verification

Run `python -m unittest discover -s tests -p test_enhancements.py -v` on Windows with the project dependencies.
The UCI test uses a stub. The local review test mocks inference. Native tests create temporary Win32 windows.
For hardware validation, use a disposable document, leave another app in the foreground, type and move the
physical mouse while requesting background edits. Check the destination, cursor position, focus, emergency
stop, and behavior during a same-window conflict. Repeat at different scaling levels, on a second display
and in fullscreen. Use authorized test accounts and a private offline game. No test requires a release upload.

## Context and demonstrations

Live can call context to save, recall or delete a named fact, preference or lesson by project.
The local SQLite store is under %LOCALAPPDATA%/Nyx. Reusing a key replaces its previous value.
Only save non-sensitive information. Recall passes matching content to the active Live session.
The tool can store a user-approved lesson when a failed action is followed by verified progress.
This offers guidance for future tasks without updating model weights.

In a voice session, ask to demonstrate a task. Wait for the Demo indicator, then show the clicks
in the selected window. Ask to save the demonstration with a project and a name, or cancel.
Only left and right press positions are sampled, up to 64 clicks over two minutes. Keyboard data
is excluded. Existing Live audio and video processing continues. Reuse requires rechecking the
screen. Pointer offsets use the selected window and refuse positions outside it.
Documentation searches send a short approved query to Microsoft Learn and return source snippets.

## Encrypted Actions archive

Set NYX_ZIP_PASSWORD in GitHub repository Actions secrets to a unique random password of at least
24 characters. Keep a separate copy in a password manager. Only trusted branch builds of
feature/nyx-enhancements in the fork can upload. Pull request jobs never receive this password.
Without the secret, CI validates encryption using a disposable password and deletes the test ZIP.
The artifact is public ciphertext with a one-day retention period. Extract the outer Actions ZIP
and open Nyx-private.zip using an AES-compatible tool such as 7-Zip. Never share the password or
redistribute the installer. Upstream has not granted binary distribution permission.
