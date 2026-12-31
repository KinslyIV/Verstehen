from fastapi import Request
from starlette.requests import HTTPConnection

from verstehen.graph.extraction_service import ExtractionService
from verstehen.plugins.service import PluginService
from verstehen.session.code_demos import CodeDemoService
from verstehen.session.files import SessionFilesService
from verstehen.session.folder_files import FolderFilesService
from verstehen.session.note_edit import NoteEditService
from verstehen.session.notes import SessionNotesService
from verstehen.session.notes_collection import NotesCollection
from verstehen.session.rewind import RewindService
from verstehen.session.sessions import SessionService
from verstehen.session.stations import StationService
from verstehen.session.stats import StatsService
from verstehen.session.syllabi import SyllabusService
from verstehen.session.turns import TurnService
from verstehen.sidechat.service import SideChatService
from verstehen.store.code_sessions import (
    CodeAgentConversationsStore,
    CodeSessionsStore,
)
from verstehen.store.database import Database
from verstehen.terminal.folder_picker import FilePicker, FolderPicker, NotePicker
from verstehen.terminal.service import TerminalService


def get_database(request: Request) -> Database:
    return request.app.state.database


def get_code_sessions_store(request: Request) -> CodeSessionsStore:
    return request.app.state.code_sessions_store


def get_code_agent_conversations_store(request: Request) -> CodeAgentConversationsStore:
    return request.app.state.code_agent_conversations_store


def get_extraction_service(request: Request) -> ExtractionService:
    return request.app.state.extraction_service


def get_folder_picker(request: HTTPConnection) -> FolderPicker | None:
    return request.app.state.folder_picker


def get_file_picker(request: HTTPConnection) -> FilePicker | None:
    return request.app.state.file_picker


def get_note_picker(request: HTTPConnection) -> NotePicker | None:
    return request.app.state.note_picker


def get_notes_collection(request: Request) -> NotesCollection:
    return request.app.state.notes_collection


def get_session_notes_service(request: Request) -> SessionNotesService:
    return request.app.state.session_notes_service


def get_note_edit_service(request: Request) -> NoteEditService:
    return request.app.state.note_edit_service


def get_rewind_service(request: Request) -> RewindService:
    return request.app.state.rewind_service


def get_session_files_service(request: Request) -> SessionFilesService:
    return request.app.state.session_files_service


def get_folder_files_service(request: Request) -> FolderFilesService:
    return request.app.state.folder_files_service


def get_terminal_service(connection: HTTPConnection) -> TerminalService:
    return connection.app.state.terminal_service


def get_turn_service(request: Request) -> TurnService:
    return request.app.state.turn_service


def get_session_service(request: Request) -> SessionService:
    return request.app.state.session_service


def get_side_chat_service(request: Request) -> SideChatService:
    return request.app.state.side_chat_service


def get_station_service(request: Request) -> StationService:
    return request.app.state.station_service


def get_stats_service(request: Request) -> StatsService:
    return request.app.state.stats_service


def get_syllabus_service(request: Request) -> SyllabusService:
    return request.app.state.syllabus_service


def get_plugin_service(request: Request) -> PluginService:
    return request.app.state.plugin_service


def get_code_demo_service(request: Request) -> CodeDemoService:
    return request.app.state.code_demo_service
