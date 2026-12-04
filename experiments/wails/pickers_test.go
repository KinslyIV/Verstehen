package main

import (
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestPickerHandler(t *testing.T) {
	tests := []struct {
		name   string
		method string
		path   string
		pick   choosePaths
		status int
		body   string
	}{
		{"folder selection", "POST", "/folder", func() ([]string, error) {
			return []string{"/tmp/project"}, nil
		}, http.StatusOK, `["/tmp/project"]`},
		{"file selection", "POST", "/files", func() ([]string, error) {
			return []string{"/tmp/one.pdf", "/tmp/file with spaces.md"}, nil
		}, http.StatusOK, `["/tmp/one.pdf","/tmp/file with spaces.md"]`},
		{"cancelled", "POST", "/files", func() ([]string, error) {
			return nil, nil
		}, http.StatusOK, "[]"},
		{"dialog unavailable", "POST", "/folder", func() ([]string, error) {
			return nil, errors.New("dialog failed")
		}, http.StatusServiceUnavailable, "The native picker could not open."},
		{"read requests never open a dialog", "GET", "/folder", nil, http.StatusMethodNotAllowed,
			"Method Not Allowed"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			var folder, files choosePaths
			if tt.path == "/folder" {
				folder = tt.pick
			} else {
				files = tt.pick
			}
			response := httptest.NewRecorder()
			pickerHandler(folder, files).ServeHTTP(response, httptest.NewRequest(tt.method, tt.path, nil))
			if response.Code != tt.status || strings.TrimSpace(response.Body.String()) != tt.body {
				t.Fatalf("got %d %q, want %d %q", response.Code, response.Body.String(), tt.status, tt.body)
			}
		})
	}
}
