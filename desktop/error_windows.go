//go:build windows

package main

import (
	"fmt"
	"os"
	"syscall"
	"unsafe"
)

func reportError(err error, defaultLaunch bool) {
	fmt.Fprintln(os.Stderr, "Pager:", err)
	if !defaultLaunch {
		return
	}
	message, convErr := syscall.UTF16PtrFromString("Pager could not open the workspace: " + err.Error())
	if convErr != nil {
		return
	}
	title, _ := syscall.UTF16PtrFromString("Pager")
	// MB_OK | MB_ICONERROR. Lazy loading keeps this implementation dependency-free.
	syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(message)), uintptr(unsafe.Pointer(title)), 0x10)
}
