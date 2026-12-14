(() => {
  const MAX_SIZE_BYTES = 10 * 1024 * 1024;
  const ALLOWED_EXTENSIONS = [".pdf", ".docx"];

  const state = {
    selectedFile: null,
    isParsing: false,
    isSaving: false,
    parseResult: null, // { parse_id, filename, data }
    savedDocumentId: null,
  };

  const uploadForm = document.getElementById("upload-form");
  const dropzone = document.getElementById("dropzone");
  const fileInput = document.getElementById("file-input");
  const fileInfo = document.getElementById("file-info");
  const fileNameEl = document.getElementById("file-name");
  const fileSizeEl = document.getElementById("file-size");
  const clearFileBtn = document.getElementById("clear-file-btn");
  const parseBtn = document.getElementById("parse-btn");
  const parseSpinner = document.getElementById("parse-spinner");
  const parseBtnText = document.getElementById("parse-btn-text");
  const statusBanner = document.getElementById("status-banner");
  const postParseActions = document.getElementById("post-parse-actions");
  const viewJsonBtn = document.getElementById("view-json-btn");
  const jsonPanel = document.getElementById("json-panel");
  const jsonOutput = document.getElementById("json-output");
  const copyJsonBtn = document.getElementById("copy-json-btn");
  const dbStatusBar = document.getElementById("db-status-bar");
  const dbStatusText = document.getElementById("db-status-text");
  const retrySaveBtn = document.getElementById("retry-save-btn");

  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function setStatus(type, message) {
    if (!message) {
      statusBanner.className = "status-banner hidden";
      statusBanner.textContent = "";
      return;
    }
    statusBanner.className = `status-banner status-${type}`;
    statusBanner.textContent = message;
  }

  function setDbStatus(type, message, showRetry = false) {
    if (!message) {
      dbStatusBar.className = "db-status-bar hidden";
      dbStatusText.textContent = "";
      retrySaveBtn.classList.add("hidden");
      return;
    }
    dbStatusBar.className = `db-status-bar db-${type}`;
    dbStatusText.textContent = message;
    if (showRetry) {
      retrySaveBtn.classList.remove("hidden");
    } else {
      retrySaveBtn.classList.add("hidden");
    }
  }

  function resetParsedState() {
    state.parseResult = null;
    state.savedDocumentId = null;
    postParseActions.classList.add("hidden");
    jsonPanel.classList.add("hidden");
    jsonOutput.textContent = "";
    setDbStatus(null, "");
  }

  function validateFile(file) {
    if (!file) return "Please select a resume file.";
    const lower = file.name.toLowerCase();
    if (!ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
      return "Unsupported file format. Please upload a PDF (.pdf) or DOCX (.docx) file.";
    }
    if (file.size === 0) {
      return "The selected file is empty (0 bytes).";
    }
    if (file.size > MAX_SIZE_BYTES) {
      return "File exceeds the 10 MB upload limit.";
    }
    return null;
  }

  function selectFile(file) {
    const validationErr = validateFile(file);
    if (validationErr) {
      state.selectedFile = null;
      fileInput.value = "";
      fileInfo.classList.add("hidden");
      parseBtn.disabled = true;
      resetParsedState();
      setStatus("error", validationErr);
      return;
    }

    state.selectedFile = file;
    fileNameEl.textContent = file.name;
    fileSizeEl.textContent = formatBytes(file.size);
    fileInfo.classList.remove("hidden");
    parseBtn.disabled = false;
    setStatus(null, "");
    resetParsedState();
  }

  dropzone.addEventListener("click", () => {
    if (!state.isParsing) fileInput.click();
  });

  dropzone.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && !state.isParsing) {
      e.preventDefault();
      fileInput.click();
    }
  });

  ["dragenter", "dragover"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.classList.add("drag-active");
    });
  });

  ["dragleave", "drop"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.classList.remove("drag-active");
    });
  });

  dropzone.addEventListener("drop", (e) => {
    if (state.isParsing) return;
    const file = e.dataTransfer?.files?.[0];
    if (file) selectFile(file);
  });

  fileInput.addEventListener("change", (e) => {
    const file = e.target?.files?.[0];
    if (file) selectFile(file);
  });

  clearFileBtn.addEventListener("click", () => {
    if (state.isParsing) return;
    state.selectedFile = null;
    fileInput.value = "";
    fileInfo.classList.add("hidden");
    parseBtn.disabled = true;
    setStatus(null, "");
    resetParsedState();
  });

  uploadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.selectedFile || state.isParsing) return;

    state.isParsing = true;
    parseBtn.disabled = true;
    parseSpinner.classList.remove("hidden");
    parseBtnText.textContent = "Parsing Resume...";
    setStatus("info", "Uploading and parsing resume...");
    resetParsedState();

    try {
      const formData = new FormData();
      formData.append("file", state.selectedFile);

      const response = await fetch("/api/resumes/parse", {
        method: "POST",
        body: formData,
      });

      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        const errDetail = payload?.detail || `Parsing failed (HTTP ${response.status}).`;
        throw new Error(errDetail);
      }

      if (!payload || !payload.parse_id || !payload.data) {
        throw new Error("Invalid response received from parser.");
      }

      state.parseResult = {
        parse_id: payload.parse_id,
        filename: payload.filename || state.selectedFile.name,
        data: payload.data,
      };

      setStatus("success", "Resume parsed successfully.");
      postParseActions.classList.remove("hidden");
    } catch (err) {
      resetParsedState();
      setStatus("error", err.message || "Network error while parsing resume.");
    } finally {
      state.isParsing = false;
      parseSpinner.classList.add("hidden");
      parseBtnText.textContent = "Upload / Parse";
      parseBtn.disabled = !state.selectedFile;
    }
  });

  async function persistParsedJson() {
    if (!state.parseResult || state.isSaving) return;

    if (state.savedDocumentId) {
      setDbStatus("success", `Saved to MongoDB (Document ID: ${state.savedDocumentId}).`, false);
      return;
    }

    state.isSaving = true;
    viewJsonBtn.disabled = true;
    retrySaveBtn.disabled = true;
    setDbStatus("saving", "Saving parsed JSON to MongoDB...", false);

    try {
      const response = await fetch("/api/resumes/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          parse_id: state.parseResult.parse_id,
          filename: state.parseResult.filename,
          data: state.parseResult.data,
        }),
      });

      const payload = await response.json().catch(() => null);
      if (!response.ok || !payload?.saved || !payload?.document_id) {
        const errMsg = payload?.detail || "Database persistence could not be confirmed.";
        throw new Error(errMsg);
      }

      state.savedDocumentId = payload.document_id;
      setDbStatus(
        "success",
        `Saved to MongoDB (Document ID: ${payload.document_id}).`,
        false
      );
    } catch (err) {
      setDbStatus(
        "error",
        `MongoDB save failed: ${err.message || "Unknown database error."}`,
        true
      );
    } finally {
      state.isSaving = false;
      viewJsonBtn.disabled = false;
      retrySaveBtn.disabled = false;
    }
  }

  viewJsonBtn.addEventListener("click", async () => {
    if (!state.parseResult) return;

    jsonOutput.textContent = JSON.stringify(state.parseResult.data, null, 2);
    jsonPanel.classList.remove("hidden");
    await persistParsedJson();
  });

  retrySaveBtn.addEventListener("click", async () => {
    await persistParsedJson();
  });

  copyJsonBtn.addEventListener("click", async () => {
    if (!jsonOutput.textContent) return;
    try {
      await navigator.clipboard.writeText(jsonOutput.textContent);
      copyJsonBtn.textContent = "Copied!";
      setTimeout(() => {
        copyJsonBtn.textContent = "Copy JSON";
      }, 1500);
    } catch {
      copyJsonBtn.textContent = "Copy failed";
      setTimeout(() => {
        copyJsonBtn.textContent = "Copy JSON";
      }, 1500);
    }
  });
})();
