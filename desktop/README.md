# Desktop launcher development

This Go module embeds `assets/Workspace.html` and opens a cached copy in the default browser. The checked-in HTML is a placeholder; release packaging must replace it with the fully self-contained workspace before compiling. The launcher does not run a web server or store API keys.

Run `go test ./...` in this directory to test the launcher. `go build` builds the executable for the current platform. For automation, `--extract <path>` writes the embedded HTML without opening a browser; `--no-open` writes it to the cache. Existing files with different contents are never overwritten. `--version` prints the desktop release version.
