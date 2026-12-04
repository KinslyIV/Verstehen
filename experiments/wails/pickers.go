package main

import (
	"encoding/json"
	"log"
	"net/http"
	"os"

	"github.com/wailsapp/wails/v3/pkg/application"
)

type choosePaths func() ([]string, error)

func nativePickers(app *application.App, window application.Window) http.Handler {
	home, _ := os.UserHomeDir()
	newDialog := func() *application.OpenFileDialogStruct {
		return app.Dialog.OpenFile().AttachToWindow(window).SetDirectory(home)
	}
	return pickerHandler(
		func() ([]string, error) {
			path, err := newDialog().
				SetTitle("Choose folder").
				CanChooseFiles(false).
				CanChooseDirectories(true).
				PromptForSingleSelection()
			if path == "" || err != nil {
				return nil, err
			}
			return []string{path}, nil
		},
		func() ([]string, error) {
			return newDialog().SetTitle("Choose files").PromptForMultipleSelection()
		},
	)
}

func pickerHandler(folder, files choosePaths) http.Handler {
	active := make(chan struct{}, 1)
	handle := func(choose choosePaths) http.HandlerFunc {
		return func(w http.ResponseWriter, r *http.Request) {
			select {
			case active <- struct{}{}:
				defer func() { <-active }()
			case <-r.Context().Done():
				return
			}
			if r.Context().Err() != nil {
				return
			}
			paths, err := choose()
			if err != nil {
				log.Printf("native picker: %v", err)
				http.Error(w, "The native picker could not open.", http.StatusServiceUnavailable)
				return
			}
			if paths == nil {
				paths = []string{}
			}
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(paths)
		}
	}
	mux := http.NewServeMux()
	mux.HandleFunc("POST /folder", handle(folder))
	mux.HandleFunc("POST /files", handle(files))
	return mux
}
