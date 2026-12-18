const STORAGE_KEY = "danceswap_ai_settings_v2";

let catalog = {
  task_modes: [],
  vton_providers: [],
  motion_providers: [],
  background_modes: [],
  env_configured: {},
  local_capabilities: {},
};

let currentTaskModeId = "full_swap";
let selectedVideoTab = "upload"; // upload | tiktok | youtube
let activeJobId = null;
let pollTimer = null;
let uploadedVideoDuration = null; // giây, đọc từ metadata của video preview

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function currentMode() {
  return catalog.task_modes.find((m) => m.id === currentTaskModeId) || catalog.task_modes[0];
}

function hasGarmentFile() {
  return Boolean(document.getElementById("garmentInput").files?.length);
}

// Engine có dùng được cho chế độ hiện tại không (cùng quy tắc với backend app/services/rules.py)
function isMotionAllowed(motion, mode = currentMode()) {
  const cats = mode?.allowed_motion_categories || [];
  return Boolean(motion.any_mode) || !cats.length || cats.includes(motion.category);
}

// Cùng thuật toán với plan_segments() ở backend: chia đều, mỗi đoạn <= giới hạn engine
function planSegments(total, limit) {
  if (!limit || total <= limit + 0.25) return [total];
  const count = Math.ceil(total / limit - 1e-6);
  return Array.from({ length: count }, () => total / count);
}

function providerMaxSeconds(motion, bgMode) {
  if (!motion) return null;
  const byBg = motion.max_seconds_by_bg || {};
  if (byBg[bgMode]) return Number(byBg[bgMode]);
  return motion.max_seconds ? Number(motion.max_seconds) : null;
}

// Làm mờ (không xóa) các engine / lựa chọn không hợp lệ cho chế độ hiện tại
function syncProviderOptions() {
  const mode = currentMode();
  const motionSel = document.getElementById("motionProvider");
  Array.from(motionSel.options).forEach((opt) => {
    const motion = catalog.motion_providers.find((p) => p.id === opt.value);
    if (!motion) return;
    const allowed = isMotionAllowed(motion, mode);
    opt.disabled = !allowed;
    const base = opt.dataset.baseLabel || opt.textContent;
    opt.dataset.baseLabel = base;
    opt.textContent = allowed ? base : `${base} — không dùng cho chế độ này`;
  });
  const curMotion = catalog.motion_providers.find((p) => p.id === motionSel.value);
  if (!curMotion || !isMotionAllowed(curMotion, mode)) {
    motionSel.value = mode.default_motion;
  }

  const vtonSel = document.getElementById("vtonProvider");
  const garmentPresent = hasGarmentFile();
  // Có ảnh quần áo (hoặc chế độ bắt buộc quần áo) thì không cho chọn "Giữ quần áo mặc định"
  const skipBlocked = mode.needs_garment === "required" || (mode.needs_garment === "optional" && garmentPresent);
  Array.from(vtonSel.options).forEach((opt) => {
    if (opt.value !== "skip") return;
    opt.disabled = skipBlocked;
  });
  if (skipBlocked && vtonSel.value === "skip") {
    vtonSel.value = mode.default_vton !== "skip" ? mode.default_vton : "fal_fashn";
  }
}

// ---- Settings persistence ----
function loadSettings() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
  } catch {
    return {};
  }
}

function saveSettings(data) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
}

function populateSettingsModal() {
  const s = loadSettings();
  document.getElementById("cfgFalKey").value = s.fal_key || "";
  document.getElementById("cfgViggleKey").value = s.viggle_api_key || "";
  document.getElementById("cfgFaceFusionDir").value = s.facefusion_dir || "";
  document.getElementById("cfgEnableFaceEnhance").checked = s.enable_face_enhance !== false;
  document.getElementById("cfgSelfHostUrl").value = s.selfhost_gpu_url || "";
  document.getElementById("cfgHfToken").value = s.hf_token || "";
  document.getElementById("cfgHfVtonSpace").value = s.hf_vton_space || "";
  document.getElementById("cfgHfIdmSpace").value = s.hf_idm_vton_space || "";
  document.getElementById("cfgHfMotionSpace").value = s.hf_motion_space || "";
}

// ---- Dropzone helpers ----
function setupDropzone({ dropzoneId, inputId, placeholderId, previewId, clearId, isVideo = false, onChange }) {
  const dz = document.getElementById(dropzoneId);
  const input = document.getElementById(inputId);
  const placeholder = document.getElementById(placeholderId);
  const preview = document.getElementById(previewId);
  const clearBtn = document.getElementById(clearId);

  function showFile(file) {
    if (!file) {
      placeholder.classList.remove("hidden");
      preview.classList.add("hidden");
      clearBtn.classList.add("hidden");
      if (isVideo) preview.removeAttribute("src");
      if (onChange) onChange(null);
      return;
    }
    const url = URL.createObjectURL(file);
    preview.src = url;
    placeholder.classList.add("hidden");
    preview.classList.remove("hidden");
    clearBtn.classList.remove("hidden");
    if (onChange) onChange(file);
  }

  dz.addEventListener("click", (e) => {
    if (e.target === clearBtn || e.target === preview) return;
    input.click();
  });

  dz.addEventListener("dragover", (e) => {
    e.preventDefault();
    dz.classList.add("dragover");
  });

  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));

  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    const file = e.dataTransfer.files?.[0];
    if (file) {
      const dt = new DataTransfer();
      dt.items.add(file);
      input.files = dt.files;
      showFile(file);
    }
  });

  input.addEventListener("change", () => {
    showFile(input.files?.[0] || null);
  });

  clearBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    input.value = "";
    showFile(null);
  });
}

// ---- Background Mode Selection ----
function selectBackgroundMode(modeId) {
  document.getElementById("backgroundModeInput").value = modeId;
  document.querySelectorAll(".bg-card").forEach((c) => {
    c.classList.toggle("active", c.dataset.modeId === modeId);
  });
  if (catalog.task_modes.length) updateProviderDetails();
}

// ---- Task Mode Switching & Dynamic Recommendations ----
function applyTaskMode(modeId, applyDefaults = true) {
  const mode = catalog.task_modes.find((m) => m.id === modeId) || catalog.task_modes[0];
  if (!mode) return;

  currentTaskModeId = mode.id;
  document.getElementById("taskModeInput").value = mode.id;
  document.getElementById("taskModeDesc").textContent = mode.description;

  document.querySelectorAll(".task-card").forEach((c) => {
    c.classList.toggle("active", c.dataset.taskId === mode.id);
  });

  // Adjust input labels & visibility based on mode
  const personLabel = document.getElementById("personFieldLabel");
  const personTitle = document.getElementById("personDzTitle");
  const personHint = document.getElementById("personDzHint");
  const garmentGroup = document.getElementById("garmentFieldGroup");
  const garmentLabel = document.getElementById("garmentFieldLabel");
  const vtonGroup = document.getElementById("vtonProviderGroup");
  const bgGroup = document.getElementById("bgModesFieldGroup");
  const motionLabel = document.getElementById("motionProviderLabel");

  if (mode.id === "face_only") {
    personLabel.innerHTML = `Ảnh khuôn mặt mới <span class="req">*Bắt buộc</span>`;
    personTitle.textContent = "Kéo thả ảnh chân dung rõ khuôn mặt";
    personHint.textContent = "Ảnh mặt chính diện, đủ sáng (InsightFace & FaceFusion giữ mặt rất nét)";
    garmentGroup.classList.add("hidden");
    vtonGroup.classList.add("hidden");
    bgGroup.classList.add("hidden");
    motionLabel.textContent = "Mô hình Thay Mặt (Face Swap)";
  } else if (mode.id === "outfit_only") {
    personLabel.innerHTML = `Ảnh người mẫu gốc <span class="opt">(Tùy chọn — bỏ trống sẽ tự cắt ảnh người từ video gốc!)</span>`;
    personTitle.textContent = "Bỏ trống để tự lấy người nhảy từ video gốc";
    personHint.textContent = "Hoặc tải lên 1 ảnh rõ hơn của chính người đó nếu muốn";
    garmentGroup.classList.remove("hidden");
    garmentLabel.innerHTML = `Ảnh bộ quần áo mới <span class="req">*Bắt buộc</span>`;
    vtonGroup.classList.remove("hidden");
    bgGroup.classList.remove("hidden");
    motionLabel.textContent = "Bước 2: Mô hình giữ động tác & nền video gốc";
  } else if (mode.id === "character_only") {
    personLabel.innerHTML = `Ảnh nhân vật (giữ quần áo mặc định) <span class="req">*Bắt buộc</span>`;
    personTitle.textContent = "Kéo thả ảnh nhân vật đã mặc sẵn trang phục";
    personHint.textContent = "Hệ thống sẽ bỏ qua bước thay đồ và giữ nguyên bộ đồ trên ảnh này";
    garmentGroup.classList.add("hidden");
    vtonGroup.classList.add("hidden");
    bgGroup.classList.remove("hidden");
    motionLabel.textContent = "Mô hình Chuyển Động Tác Nhảy (Motion Transfer)";
  } else {
    personLabel.innerHTML = `Ảnh nhân vật <span class="req">*Bắt buộc</span>`;
    personTitle.textContent = "Kéo thả hoặc nhấn chọn ảnh người";
    personHint.textContent = "Khuyên dùng ảnh rõ mặt, thấy rõ dáng người (JPG/PNG/WEBP)";
    garmentGroup.classList.remove("hidden");
    garmentLabel.innerHTML = `Ảnh bộ quần áo <span class="opt">(Tùy chọn — bỏ trống sẽ giữ đồ mặc định)</span>`;
    vtonGroup.classList.remove("hidden");
    bgGroup.classList.remove("hidden");
    motionLabel.textContent = "Bước 2: Mô hình Chuyển Động Tác Nhảy (Motion Transfer)";
  }

  if (applyDefaults) {
    const hasGarment = Boolean(document.getElementById("garmentInput").files?.length);
    const vtonVal =
      mode.id === "full_swap" && !hasGarment
        ? "skip"
        : mode.default_vton;
    document.getElementById("vtonProvider").value = vtonVal;
    document.getElementById("motionProvider").value = mode.default_motion;
    selectBackgroundMode(mode.default_bg || "video_bg");
  }

  syncProviderOptions();
  renderRecommendations(mode);
  updateProviderDetails();
}

function renderRecommendations(mode) {
  const container = document.getElementById("recommendationsList");
  container.innerHTML = "";
  const curMotion = document.getElementById("motionProvider").value;

  (mode.recommendations || []).forEach((rec) => {
    const curBg = document.getElementById("backgroundModeInput").value;
    const isActive = curMotion === rec.motion && (!rec.bg || rec.bg === curBg || !mode.show_bg_modes);
    const div = document.createElement("div");
    div.className = "rec-item" + (isActive ? " active-rec" : "");
    div.innerHTML = `
      <div class="rec-item-top">
        <span class="rec-item-title">${rec.label}</span>
        <span class="tier-badge ${rec.tier === "free" ? "tier-free" : "tier-paid"}">
          ${rec.tier === "free" ? "FREE" : "PAID"}
        </span>
      </div>
      <div class="rec-item-note">${rec.note}</div>
      <button type="button" class="btn btn-secondary btn-sm rec-apply-btn">
        ${isActive ? "✓ Đang chọn" : "Chọn cấu hình này"}
      </button>
    `;
    div.querySelector(".rec-apply-btn").addEventListener("click", () => {
      document.getElementById("vtonProvider").value = rec.vton;
      document.getElementById("motionProvider").value = rec.motion;
      syncProviderOptions();
      if (rec.bg) selectBackgroundMode(rec.bg);
      renderRecommendations(mode);
      updateProviderDetails();
    });
    container.appendChild(div);
  });
}

// ---- Catalog rendering & Cost estimation ----
async function loadCatalog() {
  const res = await fetch("/api/catalog");
  catalog = await res.json();

  // Local InsightFace status badge
  const localBadge = document.getElementById("localFaceBadge");
  if (catalog.local_capabilities?.insightface_ready) {
    localBadge.textContent = "✓ InsightFace Local: Sẵn sàng (CPU/GPU)";
    localBadge.className = "badge badge-ok";
  } else {
    localBadge.textContent = "InsightFace Local: Chưa cài wheel";
    localBadge.className = "badge badge-info";
  }

  // Render 4 Task Mode cards
  const taskGrid = document.getElementById("taskModesGrid");
  taskGrid.innerHTML = "";
  catalog.task_modes.forEach((mode) => {
    const card = document.createElement("div");
    card.className = "task-card";
    card.dataset.taskId = mode.id;
    card.innerHTML = `
      <div class="task-card-top">
        <div class="task-card-title">${mode.name}</div>
      </div>
      <span class="task-card-badge">${mode.badge}</span>
      <div class="task-card-desc">${mode.description}</div>
    `;
    card.addEventListener("click", () => applyTaskMode(mode.id, true));
    taskGrid.appendChild(card);
  });

  // Render 3 background mode cards
  const bgContainer = document.getElementById("bgModesContainer");
  bgContainer.innerHTML = "";
  catalog.background_modes.forEach((mode) => {
    const card = document.createElement("div");
    card.className = "bg-card";
    card.dataset.modeId = mode.id;
    card.innerHTML = `
      <div class="bg-card-title">${mode.name}</div>
      <div class="bg-card-desc">${mode.description}</div>
    `;
    card.addEventListener("click", () => selectBackgroundMode(mode.id));
    bgContainer.appendChild(card);
  });

  // Render VTON select
  const vtonSel = document.getElementById("vtonProvider");
  vtonSel.innerHTML = catalog.vton_providers
    .map((p) => `<option value="${p.id}">[${p.tier === "free" ? "FREE" : "PAID"}] ${p.name} (${p.price_label})</option>`)
    .join("");

  // Render Motion / FaceSwap select grouped nicely
  const motionSel = document.getElementById("motionProvider");
  const faceSwaps = catalog.motion_providers.filter((p) => p.category === "face_swap");
  const motionModels = catalog.motion_providers.filter((p) => p.category !== "face_swap");
  const optHtml = (p) =>
    `<option value="${p.id}">[${p.tier === "free" ? "FREE" : "PAID"}] ${p.name} (${p.price_label})</option>`;
  motionSel.innerHTML = `
    <optgroup label="--- Chỉ Thay Mặt (Face Swap — Nhẹ & Giữ nguyên video gốc) ---">
      ${faceSwaps.map(optHtml).join("")}
    </optgroup>
    <optgroup label="--- Chuyển Động Tác / Thay Nhân Vật & Quần Áo (Full Motion) ---">
      ${motionModels.map(optHtml).join("")}
    </optgroup>
  `;

  // Bước 3: tăng độ nét video cuối
  const enhanceSel = document.getElementById("enhanceProvider");
  enhanceSel.innerHTML = (catalog.enhance_providers || [])
    .map((p) => `<option value="${p.id}">[${p.tier === "free" ? "FREE" : "PAID"}] ${p.name}</option>`)
    .join("");
  enhanceSel.value = "ffmpeg_sharpen";
  const enhanceRes = document.getElementById("enhanceResolution");
  enhanceRes.innerHTML = (catalog.enhance_resolutions || [])
    .map((r) => `<option value="${r.id}">Xuất ${r.name}</option>`)
    .join("");
  enhanceRes.value = "1080p";

  const maxInput = document.getElementById("maxDuration");
  maxInput.max = String(catalog.max_video_seconds || 120);

  applyTaskMode("full_swap", true);
}

function updateProviderDetails() {
  const vtonId = document.getElementById("vtonProvider").value;
  const motionId = document.getElementById("motionProvider").value;
  const requested = Number(document.getElementById("maxDuration").value || 10);
  const bgMode = document.getElementById("backgroundModeInput").value;
  const hasGarment = hasGarmentFile();
  const needsVton =
    (currentTaskModeId === "outfit_only") ||
    (currentTaskModeId === "full_swap" && hasGarment);

  const vton = catalog.vton_providers.find((p) => p.id === vtonId);
  const motion = catalog.motion_providers.find((p) => p.id === motionId);

  // Độ dài thực tế sẽ xử lý = min(độ dài tối đa, giới hạn chung, phần video còn lại sau "Bắt đầu từ").
  // Giới hạn của engine không cắt bớt video: phần dài hơn được chia đoạn rồi ghép lại.
  const provLimit = providerMaxSeconds(motion, bgMode);
  let duration = Math.min(requested, catalog.max_video_seconds || 120);
  const startTime = Number(document.getElementById("startTime").value || 0);
  if (selectedVideoTab === "upload" && uploadedVideoDuration) {
    duration = Math.min(duration, Math.max(0, uploadedVideoDuration - startTime));
  }
  duration = Math.max(0, Math.round(duration * 10) / 10);
  const segments = planSegments(duration, provLimit);
  const billable = segments.reduce((sum, len) => sum + Math.max(len, catalog.min_billable_seconds || 5), 0);

  if (vton) {
    document.getElementById("vtonDesc").textContent = vton.description;
    const badge = document.getElementById("vtonTierBadge");
    badge.textContent = vton.tier === "free" ? "MIỄN PHÍ" : vton.price_label;
    badge.className = `tier-badge ${vton.tier === "free" ? "tier-free" : "tier-paid"}`;
  }

  if (motion) {
    document.getElementById("motionDesc").textContent = motion.description;
    const badge = document.getElementById("motionTierBadge");
    badge.textContent = motion.tier === "free" ? "MIỄN PHÍ" : motion.price_label;
    badge.className = `tier-badge ${motion.tier === "free" ? "tier-free" : "tier-paid"}`;
  }

  // Bước 3: tăng độ nét
  const enhanceId = document.getElementById("enhanceProvider").value;
  const enhance = (catalog.enhance_providers || []).find((p) => p.id === enhanceId);
  if (enhance) {
    document.getElementById("enhanceDesc").textContent = enhance.description;
    const badge = document.getElementById("enhanceTierBadge");
    badge.textContent = enhance.tier === "free" ? "MIỄN PHÍ" : enhance.price_label;
    badge.className = `tier-badge ${enhance.tier === "free" ? "tier-free" : "tier-paid"}`;
    // RealESRGAN chỉ phóng x2 cố định; "Không tăng nét" không dùng độ phân giải xuất
    document.getElementById("enhanceResolution").disabled = enhanceId === "none" || enhanceId === "fal_realesrgan";
  }
  const enhanceUnknownPrice = Boolean(enhance && enhance.tier !== "free" && enhance.cost_per_sec_usd == null);

  // Cost estimator
  const vtonCost = needsVton && vton ? Number(vton.estimated_cost_usd || 0) : 0;
  const motionCost = motion ? Number(motion.cost_per_sec_usd || 0) * billable : 0;
  const enhanceCost = enhance && enhance.cost_per_sec_usd ? Number(enhance.cost_per_sec_usd) * duration : 0;
  const totalUsd = vtonCost + motionCost + enhanceCost;
  const enhanceNote = enhanceUnknownPrice ? " + phí tăng nét (xem giá fal.ai)" : "";
  const costBadge = document.getElementById("costEstimateBadge");

  if (totalUsd <= 0) {
    costBadge.textContent = enhanceUnknownPrice ? `Ước tính: $0${enhanceNote}` : "Ước tính: MIỄN PHÍ";
    costBadge.className = "cost-pill free";
  } else {
    const vnd = Math.round(totalUsd * 25500).toLocaleString("vi-VN");
    const segNote = segments.length > 1 ? `, ${segments.length} đoạn` : "";
    costBadge.textContent = `Ước tính: ~$${totalUsd.toFixed(2)} (~${vnd}đ / ${duration}s${segNote})${enhanceNote}`;
    costBadge.className = "cost-pill";
  }

  // Check missing API keys or paths
  const saved = loadSettings();
  const missing = [];
  const checkKey = (reqKey) => {
    if (!reqKey) return;
    const hasEnv = Boolean(catalog.env_configured?.[reqKey]);
    const hasLocal = Boolean(saved[reqKey]);
    if (!hasEnv && !hasLocal && !missing.includes(reqKey)) {
      missing.push(reqKey);
    }
  };
  if (needsVton && vton) checkKey(vton.requires_key);
  if (motion) checkKey(motion.requires_key);
  if (enhance) checkKey(enhance.requires_key);

  const warnBox = document.getElementById("keyWarningBox");
  if (missing.length > 0) {
    const labelMap = {
      fal_key: "FAL_KEY (fal.ai)",
      viggle_api_key: "VIGGLE_API_KEY (Viggle)",
      selfhost_gpu_url: "SELFHOST_GPU_URL (Link Colab/GPU server)",
      facefusion_dir: "FACEFUSION_DIR (Thư mục FaceFusion trên máy)",
    };
    const names = missing.map((k) => labelMap[k] || k).join(", ");
    warnBox.innerHTML = `Cần cấu hình <strong>${names}</strong> trong nút <em>Cài đặt API Key / FaceFusion / Colab</em> (hoặc chọn <em>InsightFace Local</em> / <em>Chế độ Test Offline</em> để chạy miễn phí ngay).`;
    warnBox.classList.remove("hidden");
  } else {
    warnBox.classList.add("hidden");
  }

  // Cảnh báo về tổ hợp đã chọn (nền, loại đồ, prompt, giới hạn độ dài) — cùng nội dung backend ghi vào log
  const notes = [];
  const mode = currentMode();
  if (motion && mode?.show_bg_modes) {
    const bgWarn = (motion.bg_warnings || {})[bgMode];
    if (bgWarn) notes.push(bgWarn);
  }
  if (needsVton && vton) {
    const cat = document.getElementById("garmentCategory").value;
    const catWarn = (vton.category_warnings || {})[cat];
    if (catWarn) notes.push(catWarn);
  }
  if (motion?.ignores_prompt && document.getElementById("promptInput").value.trim()) {
    notes.push(`${motion.name} không nhận prompt — phần prompt sẽ bị bỏ qua.`);
  }
  if (segments.length > 1) {
    notes.push(
      `${motion.name} xử lý tối đa ${provLimit}s mỗi lần → video ${duration}s sẽ được tự chia thành ` +
        `${segments.length} đoạn (~${(duration / segments.length).toFixed(1)}s/đoạn), thay từng đoạn rồi ghép lại. ` +
        `Chỗ nối giữa các đoạn có thể hơi giật nhẹ.`
    );
  }
  if (requested > (catalog.max_video_seconds || 120)) {
    notes.push(`Độ dài tối đa cho phép là ${catalog.max_video_seconds}s (MAX_VIDEO_SECONDS trong .env).`);
  }
  const notesBox = document.getElementById("comboNotesBox");
  if (notes.length) {
    notesBox.innerHTML = notes.map((n) => `<div>⚠ ${escapeHtml(n)}</div>`).join("");
    notesBox.classList.remove("hidden");
  } else {
    notesBox.classList.add("hidden");
  }

  // Keep recommendation active highlights synced
  if (mode) renderRecommendations(mode);
}

// ---- Job rendering & polling ----
function renderJob(job) {
  document.getElementById("resultSection").classList.remove("hidden");
  document.getElementById("jobMetaLine").textContent =
    `Job #${job.id} • Chế độ: ${job.task_mode} • VTON: ${job.vton_provider} • Engine: ${job.motion_provider}` +
    (job.enhance_provider && job.enhance_provider !== "none" ? ` • Tăng nét: ${job.enhance_provider} (${job.enhance_resolution})` : "");

  const statusBadge = document.getElementById("jobStatusBadge");
  statusBadge.textContent = job.status.toUpperCase();
  statusBadge.className =
    "status-pill " +
    (job.status === "completed"
      ? "status-completed"
      : job.status === "failed"
      ? "status-failed"
      : "status-running");

  document.getElementById("progressFill").style.width = `${job.progress || 0}%`;
  document.getElementById("progressPct").textContent = `${job.progress || 0}%`;
  document.getElementById("progressText").textContent = job.step_message || "";
  document.getElementById("jobLogs").textContent = (job.logs || []).join("\n");

  const tryonImg = document.getElementById("resTryonImg");
  const tryonEmpty = document.getElementById("resTryonEmpty");
  if (job.tryon_image_url) {
    tryonImg.src = job.tryon_image_url;
    tryonImg.classList.remove("hidden");
    tryonEmpty.classList.add("hidden");
  } else if (job.person_image_url) {
    tryonImg.src = job.person_image_url;
    tryonImg.classList.remove("hidden");
    tryonEmpty.classList.add("hidden");
  } else {
    tryonImg.classList.add("hidden");
    tryonEmpty.classList.remove("hidden");
  }

  const finalVid = document.getElementById("resFinalVideo");
  const vidEmpty = document.getElementById("resVideoEmpty");
  const actions = document.getElementById("resultActions");
  if (job.final_video_url) {
    if (finalVid.dataset.loadedUrl !== job.final_video_url) {
      finalVid.src = job.final_video_url;
      finalVid.dataset.loadedUrl = job.final_video_url;
    }
    finalVid.classList.remove("hidden");
    vidEmpty.classList.add("hidden");
    actions.classList.remove("hidden");
    const dl = document.getElementById("btnDownloadVideo");
    dl.href = job.final_video_url;
    dl.download = `danceswap_${job.id}.mp4`;
  } else {
    finalVid.classList.add("hidden");
    vidEmpty.classList.remove("hidden");
    actions.classList.add("hidden");
  }
}

function startPolling(jobId) {
  activeJobId = jobId;
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    try {
      const res = await fetch(`/api/jobs/${jobId}`);
      if (!res.ok) return;
      const job = await res.json();
      renderJob(job);
      if (job.status === "completed" || job.status === "failed") {
        clearInterval(pollTimer);
        pollTimer = null;
        loadHistory();
      }
    } catch (err) {
      console.error("Poll error:", err);
    }
  }, 1500);
}

async function loadHistory() {
  const res = await fetch("/api/jobs");
  const jobs = await res.json();
  const container = document.getElementById("historyList");
  if (!jobs.length) {
    container.innerHTML = `<p class="muted">Chưa có tác vụ nào. Hãy tải ảnh &amp; video để chạy thử!</p>`;
    return;
  }
  container.innerHTML = "";
  jobs.forEach((job) => {
    const el = document.createElement("div");
    el.className = "history-item";
    const statusCls =
      job.status === "completed"
        ? "status-completed"
        : job.status === "failed"
        ? "status-failed"
        : "status-running";
    el.innerHTML = `
      <div class="history-top">
        <strong>#${escapeHtml(job.id)} (${escapeHtml(job.task_mode || "full_swap")})</strong>
        <span class="status-pill ${statusCls}">${escapeHtml(job.status)}</span>
      </div>
      <div class="history-meta">
        VTON: ${escapeHtml(job.vton_provider)}<br/>
        Engine: ${escapeHtml(job.motion_provider)}<br/>
        Nguồn: ${escapeHtml(job.video_source_type || "upload")}
      </div>
      <div class="history-actions">
        <button class="btn btn-secondary btn-sm" data-view="${job.id}">Xem</button>
        <button class="btn btn-ghost btn-sm" data-del="${job.id}">Xóa</button>
      </div>
    `;
    el.querySelector(`[data-view="${job.id}"]`).addEventListener("click", () => {
      renderJob(job);
      document.getElementById("resultSection").scrollIntoView({ behavior: "smooth" });
      if (job.status !== "completed" && job.status !== "failed") {
        startPolling(job.id);
      }
    });
    el.querySelector(`[data-del="${job.id}"]`).addEventListener("click", async () => {
      await fetch(`/api/jobs/${job.id}`, { method: "DELETE" });
      loadHistory();
    });
    container.appendChild(el);
  });
}

// ---- Init & Events ----
document.addEventListener("DOMContentLoaded", async () => {
  await loadCatalog();
  await loadHistory();

  setupDropzone({
    dropzoneId: "personDropzone",
    inputId: "personInput",
    placeholderId: "personPlaceholder",
    previewId: "personPreview",
    clearId: "clearPerson",
  });

  setupDropzone({
    dropzoneId: "garmentDropzone",
    inputId: "garmentInput",
    placeholderId: "garmentPlaceholder",
    previewId: "garmentPreview",
    clearId: "clearGarment",
    onChange: (file) => {
      const catRow = document.getElementById("garmentCategoryRow");
      const vtonSel = document.getElementById("vtonProvider");
      if (file) {
        catRow.classList.remove("hidden");
        if (vtonSel.value === "skip") {
          vtonSel.value = "fal_fashn";
        }
      } else {
        catRow.classList.add("hidden");
        if (currentTaskModeId === "full_swap") {
          vtonSel.value = "skip";
        }
      }
      syncProviderOptions();
      updateProviderDetails();
    },
  });

  setupDropzone({
    dropzoneId: "videoDropzone",
    inputId: "videoInput",
    placeholderId: "videoPlaceholder",
    previewId: "videoPreview",
    clearId: "clearVideo",
    isVideo: true,
    onChange: (file) => {
      uploadedVideoDuration = null;
      if (!file) return updateProviderDetails();
      const probe = document.createElement("video");
      probe.preload = "metadata";
      probe.onloadedmetadata = () => {
        uploadedVideoDuration = Number.isFinite(probe.duration) ? probe.duration : null;
        URL.revokeObjectURL(probe.src);
        updateProviderDetails();
      };
      probe.src = URL.createObjectURL(file);
    },
  });

  // 3 Video Source Tabs (Upload / TikTok / YouTube)
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".tab-content").forEach((c) => c.classList.remove("active"));
      btn.classList.add("active");
      selectedVideoTab = btn.dataset.tab;
      const tabMap = { upload: "tabUpload", tiktok: "tabTiktok", youtube: "tabYoutube" };
      document.getElementById(tabMap[selectedVideoTab]).classList.add("active");
      updateProviderDetails();
    });
  });

  ["vtonProvider", "motionProvider", "maxDuration", "startTime", "garmentCategory", "promptInput", "enhanceProvider", "enhanceResolution"].forEach((id) => {
    document.getElementById(id).addEventListener("change", updateProviderDetails);
    document.getElementById(id).addEventListener("input", updateProviderDetails);
  });

  // Demo quick preset button
  document.getElementById("btnDemoPreset").addEventListener("click", () => {
    const hasGarment = Boolean(document.getElementById("garmentInput").files?.length);
    document.getElementById("vtonProvider").value =
      hasGarment && (currentTaskModeId === "full_swap" || currentTaskModeId === "outfit_only")
        ? "mock_vton"
        : "skip";
    document.getElementById("motionProvider").value = "mock_motion";
    syncProviderOptions();
    updateProviderDetails();
  });

  // Settings modal
  const modal = document.getElementById("settingsModal");
  const openModal = () => {
    populateSettingsModal();
    modal.classList.remove("hidden");
  };
  const closeModal = () => modal.classList.add("hidden");

  document.getElementById("btnOpenSettings").addEventListener("click", openModal);
  document.getElementById("btnCloseSettings").addEventListener("click", closeModal);
  document.getElementById("btnCancelSettings").addEventListener("click", closeModal);
  document.getElementById("closeSettingsBackdrop").addEventListener("click", closeModal);
  document.getElementById("btnSaveSettings").addEventListener("click", () => {
    saveSettings({
      fal_key: document.getElementById("cfgFalKey").value.trim(),
      viggle_api_key: document.getElementById("cfgViggleKey").value.trim(),
      facefusion_dir: document.getElementById("cfgFaceFusionDir").value.trim(),
      enable_face_enhance: document.getElementById("cfgEnableFaceEnhance").checked,
      selfhost_gpu_url: document.getElementById("cfgSelfHostUrl").value.trim(),
      hf_token: document.getElementById("cfgHfToken").value.trim(),
      hf_vton_space: document.getElementById("cfgHfVtonSpace").value.trim(),
      hf_idm_vton_space: document.getElementById("cfgHfIdmSpace").value.trim(),
      hf_motion_space: document.getElementById("cfgHfMotionSpace").value.trim(),
    });
    updateProviderDetails();
    closeModal();
  });

  document.getElementById("btnRefreshHistory").addEventListener("click", loadHistory);

  // Submit job
  document.getElementById("jobForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const personFile = document.getElementById("personInput").files?.[0];
    const garmentFile = document.getElementById("garmentInput").files?.[0];

    if (currentTaskModeId !== "outfit_only" && !personFile) {
      alert("Vui lòng chọn ảnh nhân vật / khuôn mặt trước.");
      return;
    }
    if (currentTaskModeId === "outfit_only" && !garmentFile) {
      alert("Chế độ 'Chỉ Thay Quần Áo' yêu cầu chọn ảnh bộ quần áo muốn thay.");
      return;
    }

    const vtonChoice = document.getElementById("vtonProvider").value;
    const modeCfg = currentMode();
    if (garmentFile && modeCfg.needs_garment !== "none" && vtonChoice === "skip") {
      alert("Bạn đã tải ảnh quần áo nhưng đang chọn 'Giữ quần áo mặc định'. Hãy chọn mô hình Thay Quần Áo hoặc xóa ảnh quần áo.");
      return;
    }

    const videoFile = document.getElementById("videoInput").files?.[0];
    const tiktokUrl = document.getElementById("tiktokUrlInput").value.trim();
    const youtubeUrl = document.getElementById("youtubeUrlInput").value.trim();
    const activeUrl = selectedVideoTab === "tiktok" ? tiktokUrl : selectedVideoTab === "youtube" ? youtubeUrl : "";

    if (selectedVideoTab === "upload" && !videoFile) {
      alert("Vui lòng tải lên file video nhảy (.mp4) hoặc chuyển sang tab Link TikTok / Link YouTube.");
      return;
    }
    if (selectedVideoTab !== "upload" && !activeUrl) {
      alert(`Vui lòng dán đường dẫn video ${selectedVideoTab === "youtube" ? "YouTube" : "TikTok"}.`);
      return;
    }

    const btn = document.getElementById("btnSubmit");
    btn.disabled = true;
    btn.textContent = "Đang gửi tác vụ...";

    try {
      const fd = new FormData();
      if (personFile) fd.append("person_image", personFile);
      if (garmentFile && currentTaskModeId !== "face_only" && currentTaskModeId !== "character_only") {
        fd.append("garment_image", garmentFile);
      }
      if (selectedVideoTab === "upload" && videoFile) {
        fd.append("driving_video", videoFile);
      } else {
        fd.append("video_source_url", activeUrl);
      }
      fd.append("video_source_type", selectedVideoTab);
      fd.append("task_mode", currentTaskModeId);
      fd.append("vton_provider", document.getElementById("vtonProvider").value);
      fd.append("motion_provider", document.getElementById("motionProvider").value);
      fd.append("background_mode", document.getElementById("backgroundModeInput").value);
      fd.append("garment_category", document.getElementById("garmentCategory").value);
      fd.append("resolution", document.getElementById("resolution").value);
      fd.append("start_time", document.getElementById("startTime").value || "0");
      fd.append("max_duration", document.getElementById("maxDuration").value || "10");
      fd.append("keep_audio", document.getElementById("keepAudio").checked ? "true" : "false");
      fd.append("prompt", document.getElementById("promptInput").value.trim());
      fd.append("enhance_provider", document.getElementById("enhanceProvider").value);
      fd.append("enhance_resolution", document.getElementById("enhanceResolution").value);

      const saved = loadSettings();
      fd.append("fal_key", saved.fal_key || "");
      fd.append("viggle_api_key", saved.viggle_api_key || "");
      fd.append("facefusion_dir", saved.facefusion_dir || "");
      fd.append("enable_face_enhance", saved.enable_face_enhance === false ? "false" : "true");
      fd.append("selfhost_gpu_url", saved.selfhost_gpu_url || "");
      fd.append("hf_token", saved.hf_token || "");
      fd.append("hf_vton_space", saved.hf_vton_space || "");
      fd.append("hf_idm_vton_space", saved.hf_idm_vton_space || "");
      fd.append("hf_motion_space", saved.hf_motion_space || "");

      const res = await fetch("/api/jobs", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Không thể khởi tạo tác vụ.");
      }

      renderJob(data);
      document.getElementById("resultSection").scrollIntoView({ behavior: "smooth" });
      startPolling(data.id);
      loadHistory();
    } catch (err) {
      alert("Lỗi: " + err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Bắt đầu tạo Video AI";
    }
  });
});
