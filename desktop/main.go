// Pager opens its embedded, offline workspace in the default browser.
package main

import (
	"bytes"
	"crypto/sha256"
	_ "embed"
	"errors"
	"flag"
	"fmt"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
)

//go:embed assets/Workspace.html
var workspace []byte

const version = "0.2.0"

func main() {
	if err := run(os.Args[1:]); err != nil {
		reportError(err, len(os.Args) == 1)
		os.Exit(1)
	}
}

func run(args []string) error {
	flags := flag.NewFlagSet("Pager", flag.ContinueOnError)
	noOpen := flags.Bool("no-open", false, "extract to the application cache without opening a browser")
	extract := flags.String("extract", "", "extract workspace to this path")
	showVersion := flags.Bool("version", false, "print version")
	if err := flags.Parse(args); err != nil {
		return err
	}
	if flags.NArg() != 0 {
		return errors.New("unexpected arguments")
	}
	if *showVersion {
		fmt.Println(version)
		return nil
	}
	path := *extract
	if path == "" {
		cache, err := os.UserCacheDir()
		if err != nil {
			return fmt.Errorf("find cache directory: %w", err)
		}
		dir := filepath.Join(cache, "Pager")
		if err := os.MkdirAll(dir, 0700); err != nil {
			return fmt.Errorf("create cache directory: %w", err)
		}
		sum := sha256.Sum256(workspace)
		path = filepath.Join(dir, fmt.Sprintf("Workspace-%x.html", sum))
	}
	if err := writeOnce(path, workspace); err != nil {
		return fmt.Errorf("write workspace: %w", err)
	}
	if *noOpen || *extract != "" {
		fmt.Println(path)
		return nil
	}
	target, err := fileURL(path)
	if err != nil {
		return err
	}
	name, args, err := browserCommand(runtime.GOOS, target)
	if err != nil {
		return err
	}
	if err := exec.Command(name, args...).Run(); err != nil {
		return fmt.Errorf("open browser: %w", err)
	}
	return nil
}

// writeOnce publishes a complete file atomically without replacing an existing file.
// A matching existing file is safe to reuse. The temporary file lives in the same
// directory so its hard link can be created atomically on the same filesystem.
func writeOnce(path string, data []byte) error {
	f, err := os.CreateTemp(filepath.Dir(path), ".pager-*.tmp")
	if err != nil {
		return err
	}
	tmp := f.Name()
	defer os.Remove(tmp)
	if _, err = f.Write(data); err != nil {
		f.Close()
		return err
	}
	if err = f.Sync(); err != nil {
		f.Close()
		return err
	}
	if err = f.Close(); err != nil {
		return err
	}
	if err = os.Link(tmp, path); err == nil {
		return nil
	}
	if !errors.Is(err, os.ErrExist) {
		return err
	}
	existing, readErr := os.ReadFile(path)
	if readErr != nil {
		return readErr
	}
	if !bytes.Equal(existing, data) {
		return fmt.Errorf("%s already exists with different content", path)
	}
	return nil
}

func fileURL(path string) (string, error) {
	absolute, err := filepath.Abs(path)
	if err != nil {
		return "", fmt.Errorf("resolve workspace path: %w", err)
	}
	slash := filepath.ToSlash(absolute)
	if strings.HasPrefix(slash, "//") {
		parts := strings.SplitN(strings.TrimPrefix(slash, "//"), "/", 2)
		if len(parts) != 2 {
			return "", errors.New("invalid network path")
		}
		return (&url.URL{Scheme: "file", Host: parts[0], Path: "/" + parts[1]}).String(), nil
	}
	if !strings.HasPrefix(slash, "/") {
		slash = "/" + slash
	}
	return (&url.URL{Scheme: "file", Path: slash}).String(), nil
}

func browserCommand(goos, target string) (string, []string, error) {
	switch goos {
	case "windows":
		return "rundll32", []string{"url.dll,FileProtocolHandler", target}, nil
	case "darwin":
		return "open", []string{target}, nil
	case "linux":
		return "xdg-open", []string{target}, nil
	default:
		return "", nil, fmt.Errorf("unsupported operating system: %s", goos)
	}
}
