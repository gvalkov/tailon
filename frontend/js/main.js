import { createApp, ref } from "vue/dist/vue.esm-bundler.js";
import Multiselect from "vue-multiselect";
import Loading from "vue-loading-overlay";
import SockJS from "sockjs-client/dist/sockjs";

import LogView from "./logview.js";
import * as util from "./util.js";

var apiURL = util.endsWith(window.relativeRoot, "/") ? "ws" : "/ws";
var apiURL = [window.location.protocol, "//", window.location.host, window.relativeRoot, apiURL].join("");

const app = createApp({
    delimiters: ["<%", "%>"],
    data() {
        return {
            relativeRoot: relativeRoot,
            commandScripts: commandScripts,

            fileList: [],
            allowCommandNames: allowCommandNames,
            allowDownload: allowDownload,

            file: null,
            command: null,
            script: null,

            linesOfHistory: 2000, // 0 for infinite history
            linesToTail: 10,
            wrapLines: false,

            hideToolbar: false,
            showConfig: false,
            showLoadingOverlay: false,

            socket: null,
            isConnected: false,
        };
    },
    created() {
        this.backendConnect();
        this.command = this.allowCommandNames[0];
    },
    computed: {
        scriptInputEnabled: function () {
            return this.commandScripts[this.command] !== "";
        },
        downloadLink: function () {
            if (this.file) {
                return relativeRoot + "files/?path=" + this.file.path;
            }
            return "#";
        },
        downloadFileName: function () {
            if (this.file) {
                return this.file.path.split("/").at(-1);
            }
            return "#";
        },
    },
    methods: {
        clearLogview: function () {
            this.$refs.logview.clearLines();
        },
        backendConnect: function () {
            console.log("connecting to " + apiURL);
            this.showLoadingOverlay = true;
            this.socket = new SockJS(apiURL);
            this.socket.onopen = this.onBackendOpen;
            this.socket.onclose = this.onBackendClose;
            this.socket.onmessage = this.onBackendMessage;
        },
        onBackendOpen: function () {
            console.log("connected to backend");
            this.isConnected = true;
            this.refreshFiles();

            // After a reconnect, resume the command that was running before.
            if (this.file) {
                this.notifyBackend();
            }
        },
        onBackendClose: function () {
            console.log("disconnected from backend");
            this.isConnected = false;
            window.setTimeout(this.backendConnect, 1000);
        },
        onBackendMessage: function (message) {
            var data = JSON.parse(message.data);

            if (data.constructor === Object) {
                // Reshape into something that vue-multiselect :group-select can use.
                var fileList = [];
                Object.keys(data).forEach(function (key) {
                    var group = "__default__" === key ? "Ungrouped Files" : key;
                    fileList.push({
                        group: group,
                        files: data[key],
                    });
                });

                this.fileList = fileList;

                // Set file input to first entry in list.
                if (!this.file) {
                    this.file = fileList[0].files[0];
                }
            } else {
                var stream = data[0];
                var line = data[1];
                if (stream === "clear") {
                    // Sent by the server when it starts a new command: drop anything
                    // that arrived from the previous one.
                    this.clearLogview();
                } else {
                    this.$refs.logview.write(stream, line);
                }
            }
        },
        refreshFiles: function () {
            console.log("updating file list");
            this.socket.send("list");
        },
        notifyBackend: function () {
            var msg = {
                command: this.command,
                script: this.script,
                entry: this.file,
                nlines: this.linesToTail,
            };
            console.log("sending msg: ", msg);
            this.clearLogview();
            this.socket.send(JSON.stringify(msg));
        },
    },
    watch: {
        isConnected: function (val) {
            this.showLoadingOverlay = !val;
        },
        wrapLines: function (val) {
            this.$refs.logview.toggleWrapLines(val);
        },
        command: function (val) {
            if (val && this.isConnected) {
                this.script = this.commandScripts[val];
                this.notifyBackend();
            }
        },
        file: function (val) {
            if (val && this.isConnected) {
                this.notifyBackend();
            }
        },
    },
});

app.component("multiselect", Multiselect);
app.component("logview", LogView);
app.component("loading", Loading);
app.mount("#app");
