//go:build !windows

package main

import (
	"fmt"
	"os"
)

func reportError(err error, _ bool) {
	fmt.Fprintln(os.Stderr, "Pager:", err)
}
