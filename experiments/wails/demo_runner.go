package main

/*
#cgo pkg-config: gtk4 webkitgtk-6.0
#include <stdlib.h>
#include "demo_view.h"

extern void reportDemoEvent(uintptr_t, char *, char *);

static void report_demo_event(uintptr_t handle, const char *kind, const char *text) {
    reportDemoEvent(handle, (char *)kind, (char *)text);
}

static DemoView *start_demo(void *window, const char *html, const char *probe, const char *directory,
                            uintptr_t handle) {
    return demo_view_start(window, html, probe, directory, report_demo_event, handle);
}
*/
import "C"

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"runtime/cgo"
	"slices"
	"strings"
	"unsafe"

	"github.com/wailsapp/wails/v3/pkg/application"
)

type demoDraft struct {
	HTML  string  `json:"html"`
	Probe *string `json:"probe"`
}

type demoResult struct {
	ConsoleErrors  []string        `json:"console_errors"`
	PageErrors     []string        `json:"page_errors"`
	FailedRequests []string        `json:"failed_requests"`
	ProbeResult    json.RawMessage `json:"probe_result"`
	Probed         bool            `json:"probed"`
}

type demoEvent struct {
	kind string
	text string
}

type demoCheck struct {
	view   *C.DemoView
	done   chan struct{}
	events []demoEvent
}

//export reportDemoEvent
func reportDemoEvent(id C.uintptr_t, kind *C.char, text *C.char) {
	handle := cgo.Handle(id)
	check := handle.Value().(*demoCheck)
	event := C.GoString(kind)
	if event == "finished" {
		check.view = nil
		handle.Delete()
		close(check.done)
		return
	}
	check.events = append(check.events, demoEvent{event, C.GoString(text)})
}

func nativeDemoRunner(window *application.WebviewWindow) func(context.Context, demoDraft) (demoResult, error) {
	return func(ctx context.Context, draft demoDraft) (demoResult, error) {
		binary, err := os.Executable()
		if err != nil {
			return demoResult{}, err
		}
		directory := filepath.Join(filepath.Dir(binary), "verstehen-webkit")
		if _, err := os.Stat(filepath.Join(directory, "diagnostics.so")); err != nil {
			return demoResult{}, fmt.Errorf("WebKit request guard: %w", err)
		}
		check := &demoCheck{done: make(chan struct{})}
		probe := ""
		if draft.Probe != nil {
			probe = *draft.Probe
		}
		application.InvokeAsync(func() {
			if ctx.Err() != nil {
				close(check.done)
				return
			}
			native := window.NativeWindow()
			if native == nil {
				check.events = append(check.events, demoEvent{"checker-error", "The Wails window is unavailable."})
				close(check.done)
				return
			}
			html, expression, extension := C.CString(draft.HTML), C.CString(probe), C.CString(directory)
			defer C.free(unsafe.Pointer(html))
			defer C.free(unsafe.Pointer(expression))
			defer C.free(unsafe.Pointer(extension))
			handle := cgo.NewHandle(check)
			check.view = C.start_demo(native, html, expression, extension, C.uintptr_t(handle))
			if check.view == nil {
				handle.Delete()
				check.events = append(check.events, demoEvent{"checker-error", "The Wails demo view could not open."})
				close(check.done)
			}
		})
		select {
		case <-check.done:
			return collectDemoResult(check.events, probe != "")
		case <-ctx.Done():
			application.InvokeAsync(func() {
				if check.view != nil {
					C.demo_view_abort(check.view)
				}
			})
			return demoResult{}, ctx.Err()
		}
	}
}

func collectDemoResult(events []demoEvent, probed bool) (demoResult, error) {
	result := demoResult{ConsoleErrors: []string{}, PageErrors: []string{}, FailedRequests: []string{}, Probed: probed}
	blocked := make(map[string]int)
	network := make(map[string]int)
	page := make(map[string]int)
	console := make(map[string]int)
	nativeConsole := make(map[string]int)
	requestURLs := make([]string, 0)
	seen := make(map[string]bool)
	for _, event := range events {
		switch event.kind {
		case "console":
			console[event.text]++
			result.ConsoleErrors = append(result.ConsoleErrors, event.text)
		case "native-console":
			nativeConsole[event.text]++
		case "page-error", "timeout":
			result.PageErrors = append(result.PageErrors, event.text)
		case "probe-error":
			result.PageErrors = append(result.PageErrors, "probe failed: "+event.text)
		case "http-error":
			status, url, _ := strings.Cut(event.text, " ")
			result.ConsoleErrors = append(result.ConsoleErrors, fmt.Sprintf("HTTP %s: %s", status, url))
		case "blocked", "network-failed", "resource-error", "request-error":
			if !seen[event.text] {
				seen[event.text] = true
				requestURLs = append(requestURLs, event.text)
			}
			switch event.kind {
			case "blocked":
				blocked[event.text]++
			case "network-failed":
				network[event.text]++
			default:
				page[event.text]++
			}
		case "probe":
			if !json.Valid([]byte(event.text)) {
				return demoResult{}, errors.New("WebKit returned an invalid probe result")
			}
			result.ProbeResult = json.RawMessage(event.text)
		case "checker-error":
			return demoResult{}, errors.New(event.text)
		}
	}
	nativeMessages := make([]string, 0, len(nativeConsole))
	for message := range nativeConsole {
		nativeMessages = append(nativeMessages, message)
	}
	slices.Sort(nativeMessages)
	for _, message := range nativeMessages {
		for range nativeConsole[message] - console[message] {
			result.ConsoleErrors = append(result.ConsoleErrors, message)
		}
	}
	for _, url := range requestURLs {
		for range max(blocked[url], network[url], page[url]) {
			result.FailedRequests = append(result.FailedRequests, url)
		}
	}
	return result, nil
}

func demoHandler(run func(context.Context, demoDraft) (demoResult, error)) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var draft demoDraft
		if err := json.NewDecoder(r.Body).Decode(&draft); err != nil || strings.TrimSpace(draft.HTML) == "" {
			http.Error(w, "A demo HTML document is required.", http.StatusBadRequest)
			return
		}
		if strings.ContainsRune(draft.HTML, 0) || (draft.Probe != nil && strings.ContainsRune(*draft.Probe, 0)) {
			http.Error(w, "The demo contains an invalid null character.", http.StatusBadRequest)
			return
		}
		result, err := run(r.Context(), draft)
		if r.Context().Err() != nil {
			return
		}
		if err != nil {
			log.Printf("native demo checker: %v", err)
			http.Error(w, "The WebKitGTK demo checker could not run.", http.StatusServiceUnavailable)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(result)
	}
}
