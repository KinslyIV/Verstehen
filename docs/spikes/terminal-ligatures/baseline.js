import { Terminal } from "@xterm/xterm";
import { WebglAddon } from "@xterm/addon-webgl";
import "@xterm/xterm/css/xterm.css";

const terminal = new Terminal();
terminal.loadAddon(new WebglAddon());
window.terminal = terminal;
