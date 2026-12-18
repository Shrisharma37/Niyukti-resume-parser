(() => {
  const MAX_SIZE_BYTES = 10 * 1024 * 1024;
  const ALLOWED_EXTENSIONS = [".pdf", ".docx"];

  const state = {
    registrationValid: false,
    portalUrl: null,
    studentDetails: null,
    selectedFile: null,
    isParsing: false,
    isSaving: false,
    parseResult: null, // { parse_id, filename, data }
    combinedData: null,
    savedDocumentId: null,
  };

  const registrationBanner = document.getElementById("registration-banner");
  const registrationBannerText = document.getElementById("registration-banner-text");
  const registrationPortalLink = document.getElementById("registration-portal-link");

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
  const postParseSubtitle = document.getElementById("post-parse-subtitle");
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

  function buildStudentPortalHref(portalUrl) {
    if (!portalUrl) return "/student";
    const cleaned = portalUrl.replace(/\/+$/, "");
    return cleaned.endsWith("/student") ? cleaned : `${cleaned}/student`;
  }

  function setRegistrationLocked(message, portalUrl = null, type = "error") {
    state.registrationValid = false;
    state.studentDetails = null;
    if (portalUrl) {
      state.portalUrl = portalUrl;
    }
    registrationBanner.className = `status-banner status-${type}`;
    registrationBannerText.textContent = message;

    if (type === "error") {
      registrationPortalLink.href = buildStudentPortalHref(portalUrl || state.portalUrl);
      registrationPortalLink.classList.remove("hidden");
    } else {
      registrationPortalLink.classList.add("hidden");
    }

    dropzone.classList.add("dropzone-disabled");
    dropzone.setAttribute("aria-disabled", "true");
    fileInput.disabled = true;
    parseBtn.disabled = true;
  }

  function setRegistrationVerified(details, portalUrl = null) {
    state.registrationValid = true;
    state.studentDetails = details;
    if (portalUrl) {
      state.portalUrl = portalUrl;
    }
    registrationBanner.className = "status-banner status-success";
    registrationBannerText.textContent =
      `Registered Student: ${details.name} (${details.enrollment} • ${details.branch} • Class of ${details.graduation_year})`;
    registrationPortalLink.classList.add("hidden");

    dropzone.classList.remove("dropzone-disabled");
    dropzone.removeAttribute("aria-disabled");
    fileInput.disabled = false;
    parseBtn.disabled = !state.selectedFile;
  }

  async function verifyRegistrationContext() {
    setRegistrationLocked("Verifying student registration session...", null, "info");
    try {
      const response = await fetch("/student/context", {
        method: "GET",
        credentials: "same-origin",
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok || !payload?.valid || !payload?.student_details) {
        const msg =
          payload?.detail ||
          "Registration required. Please complete student registration before uploading a resume.";
        setRegistrationLocked(msg, payload?.portal_url || null, "error");
        return;
      }
      setRegistrationVerified(payload.student_details, payload?.portal_url || null);
    } catch {
      setRegistrationLocked(
        "Unable to verify registration session. Please refresh or register again.",
        null,
        "error"
      );
    }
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

  function updateViewJsonButtonText() {
    const isHidden = jsonPanel.classList.contains("hidden");
    viewJsonBtn.textContent = isHidden ? "View JSON" : "Hide JSON";
  }

  function resetParsedState() {
    state.parseResult = null;
    state.combinedData = null;
    state.savedDocumentId = null;
    postParseActions.classList.add("hidden");
    jsonPanel.classList.add("hidden");
    jsonOutput.textContent = "";
    setDbStatus(null, "");
    updateViewJsonButtonText();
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
    if (!state.registrationValid) return;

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
    if (state.registrationValid && !state.isParsing && !state.isSaving) {
      fileInput.click();
    }
  });

  dropzone.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && state.registrationValid && !state.isParsing && !state.isSaving) {
      e.preventDefault();
      fileInput.click();
    }
  });

  ["dragenter", "dragover"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (state.registrationValid) {
        dropzone.classList.add("drag-active");
      }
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
    if (!state.registrationValid || state.isParsing || state.isSaving) return;
    const file = e.dataTransfer?.files?.[0];
    if (file) selectFile(file);
  });

  fileInput.addEventListener("change", (e) => {
    const file = e.target?.files?.[0];
    if (file) selectFile(file);
  });

  clearFileBtn.addEventListener("click", () => {
    if (state.isParsing || state.isSaving) return;
    state.selectedFile = null;
    fileInput.value = "";
    fileInfo.classList.add("hidden");
    parseBtn.disabled = true;
    setStatus(null, "");
    resetParsedState();
  });

  async function persistParsedJson() {
    if (!state.parseResult || state.isSaving) return;

    if (state.savedDocumentId) {
      setDbStatus("success", `Saved to MongoDB (Document ID: ${state.savedDocumentId}).`, false);
      setStatus("success", "Resume parsed and combined record saved to MongoDB.");
      return;
    }

    state.isSaving = true;
    retrySaveBtn.disabled = true;
    parseBtn.disabled = true;
    setDbStatus("saving", "Merging student details and saving to MongoDB...", false);

    try {
      const response = await fetch("/api/resumes/save", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          parse_id: state.parseResult.parse_id,
          filename: state.parseResult.filename,
          data: state.parseResult.data,
        }),
      });

      const payload = await response.json().catch(() => null);
      if (!response.ok || !payload?.saved || !payload?.document_id) {
        if (response.status === 401 || response.status === 410) {
          setRegistrationLocked(
            payload?.detail || "Registration session invalid or expired. Please register again.",
            null,
            "error"
          );
        }
        const errMsg = payload?.detail || "Database persistence could not be confirmed.";
        throw new Error(errMsg);
      }

      state.savedDocumentId = payload.document_id;
      state.combinedData = payload.data || state.parseResult.data;
      jsonOutput.textContent = JSON.stringify(state.combinedData, null, 2);
      jsonPanel.classList.remove("hidden");
      updateViewJsonButtonText();

      if (postParseSubtitle) {
        postParseSubtitle.textContent =
          "Combined student and resume JSON saved to MongoDB. Click Hide/View JSON to toggle preview.";
      }

      setDbStatus(
        "success",
        `Saved to MongoDB (Document ID: ${payload.document_id}).`,
        false
      );
      setStatus("success", "Resume parsed and combined record saved to MongoDB.");
    } catch (err) {
      setDbStatus(
        "error",
        `MongoDB save failed: ${err.message || "Unknown database error."}`,
        true
      );
      setStatus(
        "error",
        "Resume parsed, but saving to MongoDB failed. Click Retry Save below without re-uploading."
      );
    } finally {
      state.isSaving = false;
      retrySaveBtn.disabled = false;
      parseBtn.disabled = !state.registrationValid || !state.selectedFile;
    }
  }

  uploadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.registrationValid) {
      setStatus("error", "Please complete student registration before parsing a resume.");
      return;
    }
    if (!state.selectedFile || state.isParsing || state.isSaving) return;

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
        credentials: "same-origin",
        body: formData,
      });

      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        if (response.status === 401 || response.status === 410) {
          setRegistrationLocked(
            payload?.detail || "Registration session invalid or expired. Please register again.",
            null,
            "error"
          );
        }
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

      jsonOutput.textContent = JSON.stringify(state.parseResult.data, null, 2);
      postParseActions.classList.remove("hidden");
      jsonPanel.classList.remove("hidden");
      updateViewJsonButtonText();
      setStatus("info", "Resume parsed. Saving combined student and resume JSON to MongoDB...");

      state.isParsing = false;
      parseSpinner.classList.add("hidden");
      parseBtnText.textContent = "Upload / Parse";

      await persistParsedJson();
    } catch (err) {
      resetParsedState();
      setStatus("error", err.message || "Network error while parsing resume.");
    } finally {
      state.isParsing = false;
      parseSpinner.classList.add("hidden");
      parseBtnText.textContent = "Upload / Parse";
      parseBtn.disabled = !state.registrationValid || !state.selectedFile;
    }
  });

  viewJsonBtn.addEventListener("click", () => {
    if (!state.parseResult) return;
    jsonPanel.classList.toggle("hidden");
    updateViewJsonButtonText();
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

  verifyRegistrationContext();
})();
