package main

import (
	"bytes"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func TestWriteOnce(t *testing.T) {
	path := filepath.Join(t.TempDir(), "workspace with spaces.html")
	original := []byte("<!doctype html><title>Pager</title>")
	if err := writeOnce(path, original); err != nil {
		t.Fatal(err)
	}
	if err := writeOnce(path, original); err != nil {
		t.Fatalf("reuse: %v", err)
	}
	if err := writeOnce(path, []byte("different")); err == nil {
		t.Fatal("replaced existing file")
	}
	got, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(got, original) {
		t.Fatal("existing content changed")
	}
	entries, err := os.ReadDir(filepath.Dir(path))
	if err != nil {
		t.Fatal(err)
	}
	if len(entries) != 1 {
		t.Fatalf("temporary file left behind: %v", entries)
	}
}

func TestFileURLWithSpaces(t *testing.T) {
	path := filepath.Join(t.TempDir(), "workspace with spaces.html")
	got, err := fileURL(path)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.HasPrefix(got, "file:///") || !strings.Contains(got, "workspace%20with%20spaces.html") {
		t.Fatalf("invalid file URL: %q", got)
	}
}

func TestBrowserCommand(t *testing.T) {
	target := "file:///a%20b/Workspace.html"
	tests := []struct {
		goos, name string
		args       []string
	}{
		{"windows", "rundll32", []string{"url.dll,FileProtocolHandler", target}},
		{"darwin", "open", []string{target}},
		{"linux", "xdg-open", []string{target}},
	}
	for _, tt := range tests {
		t.Run(tt.goos, func(t *testing.T) {
			name, args, err := browserCommand(tt.goos, target)
			if err != nil || name != tt.name || !reflect.DeepEqual(args, tt.args) {
				t.Fatalf("got %s %v %v", name, args, err)
			}
		})
	}
	if _, _, err := browserCommand("other", target); err == nil {
		t.Fatal("expected unsupported OS error")
	}
}

func TestExtract(t *testing.T) {
	path := filepath.Join(t.TempDir(), "workspace.html")
	if err := run([]string{"--extract", path, "--no-open"}); err != nil {
		t.Fatal(err)
	}
	got, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(got, workspace) {
		t.Fatal("embedded content did not match extraction")
	}
}
