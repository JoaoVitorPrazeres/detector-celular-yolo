const PAGE_SIZE = 12;
const PAGE_QUERY_SIZE = PAGE_SIZE + 1;

const elements = {
  clock: document.querySelector("#clock"),
  themeToggle: document.querySelector("#theme-toggle"),
  logout: document.querySelector("#logout-button"),
  connection: document.querySelector("#connection-label"),
  statusDot: document.querySelector("#status-dot"),
  statusLabel: document.querySelector("#status-label"),
  cameraMessage: document.querySelector("#camera-message"),
  cameraGrid: document.querySelector("#camera-grid"),
  addCameraOpen: document.querySelector("#add-camera-open"),
  cameraForm: document.querySelector("#camera-form"),
  cameraFormTitle: document.querySelector("#camera-form-title"),
  cameraFormDescription: document.querySelector("#camera-form-description"),
  cameraFormHint: document.querySelector("#camera-form-hint"),
  cameraFormCancel: document.querySelector("#add-camera-cancel"),
  cameraFormSubmit: document.querySelector("#camera-form-submit"),
  cameraName: document.querySelector("#camera-name"),
  cameraSourceType: document.querySelector("#camera-source-type"),
  cameraUsbFields: document.querySelector("#camera-usb-fields"),
  cameraUsbIndex: document.querySelector("#camera-usb-index"),
  cameraNetworkFields: document.querySelector("#camera-network-fields"),
  cameraStreamUrl: document.querySelector("#camera-stream-url"),
  refresh: document.querySelector("#refresh-button"),
  grid: document.querySelector("#gallery-grid"),
  message: document.querySelector("#gallery-message"),
  count: document.querySelector("#image-count"),
  pageLabel: document.querySelector("#page-label"),
  previous: document.querySelector("#previous-page"),
  next: document.querySelector("#next-page"),
  filterCamera: document.querySelector("#filter-camera"),
  filterStart: document.querySelector("#filter-start"),
  filterEnd: document.querySelector("#filter-end"),
  clearFilter: document.querySelector("#clear-filter"),
  imageDirectoryForm: document.querySelector("#image-directory-form"),
  imageDirectory: document.querySelector("#image-directory"),
  imageDirectorySubmit: document.querySelector("#image-directory-submit"),
  notice: document.querySelector("#notice"),
};

function setTheme(theme, persist = false) {
  document.documentElement.dataset.theme = theme;
  const isDark = theme === "dark";
  elements.themeToggle.setAttribute("aria-pressed", String(isDark));
  elements.themeToggle.setAttribute(
    "aria-label",
    isDark ? "Ativar tema claro" : "Ativar tema escuro",
  );
  document.querySelector('meta[name="theme-color"]').content =
    isDark ? "#0E0E1B" : "#F8F9FC";
  if (persist) {
    try {
      window.localStorage.setItem("sentinela-theme", theme);
    } catch {
      showNotice("Não foi possível salvar a preferência de tema neste navegador.", true);
    }
  }
}

let cameras = [];
let cameraCards = new Map();
let selectedCameraId = null;
let editingCameraId = null;
let currentOffset = 0;
let totalImages = 0;
let notificationTimer;
let themeManuallySelected = false;

function updateClock() {
  elements.clock.textContent = new Intl.DateTimeFormat("pt-BR", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(new Date());
}

elements.themeToggle.addEventListener("click", () => {
  const nextTheme =
    document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  themeManuallySelected = true;
  setTheme(nextTheme, true);
});

elements.logout.addEventListener("click", async () => {
  elements.logout.disabled = true;
  try {
    await request("/api/auth/logout", { method: "POST" });
    window.location.assign("/login");
  } catch (error) {
    elements.logout.disabled = false;
    showNotice(`Não foi possível encerrar a sessão: ${error.message}`, true);
  }
});

function showNotice(message, isError = false) {
  window.clearTimeout(notificationTimer);
  elements.notice.textContent = message;
  elements.notice.classList.toggle("is-error", isError);
  elements.notice.classList.add("is-visible");
  notificationTimer = window.setTimeout(() => {
    elements.notice.classList.remove("is-visible");
  }, 4200);
}

setTheme(document.documentElement.dataset.theme);

const systemThemePreference = window.matchMedia("(prefers-color-scheme: dark)");
systemThemePreference.addEventListener("change", (event) => {
  let savedTheme = null;
  try {
    savedTheme = window.localStorage.getItem("sentinela-theme");
  } catch {
    savedTheme = null;
  }
  if (!themeManuallySelected && savedTheme !== "light" && savedTheme !== "dark") {
    setTheme(event.matches ? "dark" : "light");
  }
});

async function request(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers: {
      Accept: "application/json",
      ...options.headers,
    },
  });

  if (!response.ok) {
    let detail = `A solicitação falhou (${response.status}).`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") {
        detail = body.detail;
      } else if (Array.isArray(body.detail)) {
        detail = body.detail.map((item) => item.msg).filter(Boolean).join(" ");
      }
    } catch {
      // Keep the HTTP status message when the response is not JSON.
    }
    throw new Error(detail);
  }
  return response;
}

function makeElement(tag, className, text = "") {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
}

function createCameraCard(camera) {
  const article = makeElement("article", "panel camera-card");
  article.dataset.cameraId = camera.id;

  const heading = makeElement("div", "camera-card-heading");
  const titleGroup = makeElement("div", "camera-title-group");
  titleGroup.append(
    makeElement("p", "eyebrow", "CÂMERA"),
    makeElement("h2", "camera-name", camera.name),
    makeElement("span", "camera-id", `ID: ${camera.id}`),
  );
  const badge = makeElement("span", "stream-badge camera-status");
  badge.dataset.role = "status";
  badge.textContent = "PARADA";
  heading.append(titleGroup, badge);

  const videoFrame = makeElement("div", "video-frame camera-video-frame");
  const image = document.createElement("img");
  image.className = "camera-stream";
  image.alt = `Transmissão da câmera ${camera.name} com marcações de celulares`;
  image.width = 1280;
  image.height = 720;
  image.addEventListener("load", () => {
    if (selectedCameraId === camera.id) {
      videoFrame.classList.add("is-live");
      badge.textContent = "AO VIVO";
      badge.classList.add("is-live");
    }
  });
  image.addEventListener("error", () => {
    videoFrame.classList.remove("is-live");
    badge.textContent = "SEM SINAL";
    badge.classList.remove("is-live");
    const failedSource = image.src;
    window.setTimeout(() => {
      const current = cameras.find((item) => item.id === camera.id);
      if (
        selectedCameraId === camera.id &&
        current?.running &&
        image.src === failedSource
      ) {
        image.src = `/api/cameras/${encodeURIComponent(camera.id)}/video?at=${Date.now()}`;
      }
    }, 1500);
  });

  const placeholder = makeElement("div", "video-placeholder camera-placeholder");
  placeholder.setAttribute("aria-live", "polite");
  placeholder.append(
    makeElement("span", "camera-icon", "S"),
    makeElement("strong", "camera-placeholder-title", "Selecione para visualizar"),
    makeElement(
      "span",
      "camera-placeholder-copy",
      "O vídeo será aberto somente para a câmera selecionada.",
    ),
  );
  for (const corner of ["tl", "tr", "bl", "br"]) {
    videoFrame.append(makeElement("span", `video-corner video-corner-${corner}`));
  }
  videoFrame.prepend(image, placeholder);

  const metrics = makeElement("div", "camera-card-metrics");
  const fps = makeElement("p", "metric-value");
  fps.append(makeElement("span", "camera-fps", "0.0"), makeElement("small", "", "FPS"));
  const lastDetection = makeElement("p", "camera-last-detection", "Nenhuma detecção");
  lastDetection.dataset.role = "last-detection";
  const error = makeElement("p", "camera-error");
  error.dataset.role = "error";
  metrics.append(fps, lastDetection, error);

  const footer = makeElement("div", "camera-card-actions");
  const previewButton = makeElement("button", "button button-page", "Visualizar");
  previewButton.type = "button";
  previewButton.dataset.action = "preview";
  previewButton.setAttribute("aria-pressed", "false");
  previewButton.addEventListener("click", () => selectCamera(camera.id));
  const startButton = makeElement("button", "button button-start", "Iniciar");
  startButton.type = "button";
  startButton.dataset.action = "start";
  startButton.addEventListener("click", () => controlCamera(camera.id, "start"));
  const stopButton = makeElement("button", "button button-stop", "Parar");
  stopButton.type = "button";
  stopButton.dataset.action = "stop";
  stopButton.disabled = true;
  stopButton.addEventListener("click", () => controlCamera(camera.id, "stop"));

  footer.append(previewButton, startButton, stopButton);

  const management = makeElement("div", "camera-management");
  management.dataset.role = "management";
  const managementActions = makeElement("div", "camera-management-actions");
  const editButton = makeElement("button", "button button-page", "Editar");
  editButton.type = "button";
  editButton.dataset.action = "edit";
  editButton.addEventListener("click", () => openCameraForm(camera.id));
  const removeButton = makeElement("button", "button button-stop", "Remover");
  removeButton.type = "button";
  removeButton.dataset.action = "remove";
  removeButton.addEventListener("click", () => removeCamera(camera.id));
  managementActions.append(editButton, removeButton);
  const managementHint = makeElement(
    "p",
    "camera-management-hint",
    "Pare a câmera para editar ou remover.",
  );
  managementHint.hidden = true;
  management.append(managementActions, managementHint);

  article.append(heading, videoFrame, metrics, footer, management);
  cameraCards.set(camera.id, article);
  return article;
}

function renderCameras(nextCameras) {
  const previousIds = cameras.map((camera) => camera.id).join(",");
  const nextIds = nextCameras.map((camera) => camera.id).join(",");
  cameras = nextCameras;

  if (previousIds !== nextIds) {
    for (const card of cameraCards.values()) {
      card.querySelector(".camera-stream").removeAttribute("src");
    }
    cameraCards = new Map();
    elements.cameraGrid.replaceChildren(
      ...cameras.map((camera) => createCameraCard(camera)),
    );
    if (!cameras.some((camera) => camera.id === selectedCameraId)) {
      selectedCameraId = cameras[0]?.id ?? null;
    }
    updateCameraFilter();
  }

  for (const camera of cameras) updateCameraCard(camera);
  updateSystemSummary();
  elements.cameraGrid.setAttribute("aria-busy", "false");
  elements.cameraMessage.textContent = cameras.length
    ? ""
    : "Nenhuma câmera foi configurada.";
}

function updateCameraCard(camera) {
  const card = cameraCards.get(camera.id);
  if (!card) return;

  const running = camera.running;
  const selected = camera.id === selectedCameraId;
  const status = card.querySelector('[data-role="status"]');
  const preview = card.querySelector('[data-action="preview"]');
  const start = card.querySelector('[data-action="start"]');
  const stop = card.querySelector('[data-action="stop"]');
  const management = card.querySelector('[data-role="management"]');
  const edit = card.querySelector('[data-action="edit"]');
  const remove = card.querySelector('[data-action="remove"]');
  const frame = card.querySelector(".camera-video-frame");
  const image = card.querySelector(".camera-stream");
  const placeholderTitle = card.querySelector(".camera-placeholder-title");
  const placeholderCopy = card.querySelector(".camera-placeholder-copy");
  const error = card.querySelector('[data-role="error"]');

  card.querySelector(".camera-name").textContent = camera.name;
  image.alt = `Transmissão da câmera ${camera.name} com marcações de celulares`;
  status.textContent = running
    ? camera.error
      ? "RECONECTANDO"
      : "ATIVA"
    : camera.error
      ? "FALHA"
      : "PARADA";
  status.classList.toggle("is-live", running && !camera.error);
  status.classList.toggle("is-error", Boolean(camera.error));
  card.classList.toggle("is-selected", selected);
  preview.setAttribute("aria-pressed", String(selected));
  start.disabled = running;
  stop.disabled = !running;
  management.hidden = !camera.editable;
  edit.disabled = running;
  remove.disabled = running;
  card.querySelector(".camera-management-hint").hidden =
    !camera.editable || !running;
  card.querySelector(".camera-fps").textContent = Number(camera.fps).toFixed(1);
  card.querySelector('[data-role="last-detection"]').textContent = camera.last_detection_at
    ? new Intl.DateTimeFormat("pt-BR", {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(new Date(camera.last_detection_at))
    : "Nenhuma detecção";
  error.textContent = camera.error ?? "";

  if (selected && running && !image.hasAttribute("src")) {
    image.src = `/api/cameras/${encodeURIComponent(camera.id)}/video?at=${Date.now()}`;
    placeholderTitle.textContent = "Conectando à transmissão…";
    placeholderCopy.textContent = "A câmera selecionada usa a única conexão de vídeo ativa.";
  } else if (!selected || !running) {
    if (image.hasAttribute("src")) image.removeAttribute("src");
    frame.classList.remove("is-live");
    placeholderTitle.textContent = running
      ? "Selecione para visualizar"
      : "Inicie a detecção para visualizar";
    placeholderCopy.textContent = running
      ? "O vídeo será aberto somente para a câmera selecionada."
      : "O vídeo aparecerá aqui quando a detecção estiver ativa.";
  }
  if (camera.error) {
    frame.classList.remove("is-live");
    placeholderTitle.textContent = running
      ? "Reconectando à câmera…"
      : "Falha na câmera";
    placeholderCopy.textContent = camera.error;
  }
}

function updateSystemSummary() {
  const active = cameras.filter((camera) => camera.running).length;
  const hasError = cameras.some((camera) => camera.error);
  const reconnecting = cameras.some((camera) => camera.running && camera.error);
  elements.statusLabel.textContent = reconnecting
    ? "Reconectando"
    : hasError
      ? "Atenção"
      : `${active} de ${cameras.length} ativas`;
  elements.statusDot.classList.toggle("is-running", active > 0 && !hasError);
  elements.statusDot.classList.toggle("is-error", hasError);
  elements.connection.textContent = hasError
    ? "Verifique as fontes"
    : "Serviço conectado";
  document.querySelector(".system-indicator").style.background = hasError
    ? "var(--danger)"
    : "var(--green)";
}

function updateCameraFilter() {
  const selected = elements.filterCamera.value;
  const options = [new Option("Todas as câmeras", "")];
  for (const camera of cameras) {
    options.push(new Option(camera.name, camera.id));
  }
  elements.filterCamera.replaceChildren(...options);
  if (cameras.some((camera) => camera.id === selected)) {
    elements.filterCamera.value = selected;
  }
}

function selectCamera(cameraId) {
  selectedCameraId = cameraId;
  for (const camera of cameras) updateCameraCard(camera);
}

async function refreshImageDirectory() {
  try {
    const response = await request("/api/settings/images");
    const settings = await response.json();
    elements.imageDirectory.value = settings.directory;
  } catch (error) {
    showNotice(`Não foi possível carregar a pasta de imagens: ${error.message}`, true);
  }
}

async function updateImageDirectory(event) {
  event.preventDefault();
  if (!elements.imageDirectoryForm.reportValidity()) return;

  elements.imageDirectorySubmit.disabled = true;
  elements.imageDirectorySubmit.setAttribute("aria-busy", "true");
  try {
    const response = await request("/api/settings/images", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ directory: elements.imageDirectory.value.trim() }),
    });
    const settings = await response.json();
    elements.imageDirectory.value = settings.directory;
    showNotice("Pasta de imagens atualizada.");
    await refreshGallery({ resetOffset: true });
  } catch (error) {
    showNotice(`Não foi possível alterar a pasta de imagens: ${error.message}`, true);
  } finally {
    elements.imageDirectorySubmit.disabled = false;
    elements.imageDirectorySubmit.removeAttribute("aria-busy");
  }
}

async function refreshCameras() {
  try {
    const response = await request("/api/cameras");
    elements.cameraMessage.classList.remove("is-error");
    renderCameras(await response.json());
    elements.connection.textContent = cameras.some((camera) => camera.error)
      ? "Verifique as fontes"
      : "Serviço conectado";
  } catch (error) {
    elements.cameraMessage.textContent = `Não foi possível carregar as câmeras: ${error.message}`;
    elements.cameraMessage.classList.add("is-error");
    elements.connection.textContent = "Sem conexão";
    elements.statusLabel.textContent = "Indisponível";
    elements.statusDot.classList.remove("is-running");
    elements.statusDot.classList.add("is-error");
    showNotice(error.message, true);
  }
}

async function controlCamera(cameraId, action) {
  const card = cameraCards.get(cameraId);
  const button = card?.querySelector(`[data-action="${action}"]`);
  if (!button) return;

  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  try {
    const response = await request(
      `/api/cameras/${encodeURIComponent(cameraId)}/${action}`,
      { method: "POST" },
    );
    const result = await response.json();
    showNotice(result.running ? "Detecção iniciada." : "Detecção parada.");
  } catch (error) {
    showNotice(`Não foi possível ${action === "start" ? "iniciar" : "parar"} a câmera: ${error.message}`, true);
  } finally {
    button.removeAttribute("aria-busy");
    await refreshCameras();
  }
}

function updateCameraSourceFields() {
  const sourceType = elements.cameraSourceType.value;
  const isUsb = sourceType === "usb";
  const isNetwork = ["rtsp", "http", "https"].includes(sourceType);
  elements.cameraUsbFields.hidden = !isUsb;
  elements.cameraNetworkFields.hidden = !isNetwork;
  elements.cameraUsbIndex.required = isUsb;
  elements.cameraStreamUrl.required = isNetwork;
  elements.cameraStreamUrl.placeholder =
    sourceType === "rtsp"
      ? "rtsp://camera.local:554/stream"
      : sourceType === "https"
        ? "https://camera.local:8443/video"
        : "http://camera.local:8080/video";
}

function openCameraForm(cameraId = null) {
  elements.cameraForm.reset();
  editingCameraId = cameraId;
  const camera = cameras.find((item) => item.id === cameraId);
  elements.cameraFormTitle.textContent = camera
    ? `Editar ${camera.name}`
    : "Adicionar uma câmera";
  elements.cameraFormDescription.textContent = camera
    ? "A URL atual não é exibida. Informe uma nova URL somente para trocar a conexão."
    : "As configurações serão salvas neste servidor.";
  elements.cameraFormHint.textContent = camera
    ? `ID da câmera: ${camera.id}. O ID não pode ser alterado.`
    : "Depois de cadastrar, inicie a câmera no cartão correspondente.";
  elements.cameraFormSubmit.textContent = camera ? "Salvar alterações" : "Salvar câmera";
  if (camera) {
    elements.cameraName.value = camera.name;
    elements.cameraSourceType.value = "keep";
    elements.cameraSourceType.querySelector('[value="keep"]').hidden = false;
  } else {
    elements.cameraSourceType.value = "usb";
    elements.cameraSourceType.querySelector('[value="keep"]').hidden = true;
  }
  updateCameraSourceFields();
  elements.cameraForm.hidden = false;
  elements.cameraName.focus();
}

function closeCameraForm() {
  elements.cameraForm.reset();
  elements.cameraForm.hidden = true;
  editingCameraId = null;
  elements.cameraFormTitle.textContent = "Adicionar uma câmera";
  elements.cameraFormDescription.textContent = "As configurações serão salvas neste servidor.";
  elements.cameraFormHint.textContent = "Depois de cadastrar, inicie a câmera no cartão correspondente.";
  elements.cameraFormSubmit.textContent = "Salvar câmera";
  elements.cameraSourceType.querySelector('[value="keep"]').hidden = true;
  elements.cameraSourceType.value = "usb";
  updateCameraSourceFields();
}

async function addCamera(event) {
  event.preventDefault();
  if (!elements.cameraForm.reportValidity()) return;

  const sourceType = elements.cameraSourceType.value;
  const payload = { name: elements.cameraName.value.trim() };
  if (sourceType !== "keep") {
    payload.source_type = sourceType;
    if (sourceType === "usb") {
      payload.usb_index = Number(elements.cameraUsbIndex.value);
    } else {
      payload.stream_url = elements.cameraStreamUrl.value.trim();
    }
  }

  elements.cameraFormSubmit.disabled = true;
  elements.cameraFormSubmit.setAttribute("aria-busy", "true");
  try {
    await request(
      editingCameraId
        ? `/api/cameras/${encodeURIComponent(editingCameraId)}`
        : "/api/cameras",
      {
        method: editingCameraId ? "PATCH" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    );
    const wasEditing = Boolean(editingCameraId);
    closeCameraForm();
    showNotice(
      wasEditing
        ? "Câmera atualizada com sucesso."
        : "Câmera cadastrada. Inicie-a pelo cartão para começar.",
    );
    await refreshCameras();
  } catch (error) {
    showNotice(
      `Não foi possível ${editingCameraId ? "atualizar" : "cadastrar"} a câmera: ${error.message}`,
      true,
    );
  } finally {
    elements.cameraFormSubmit.disabled = false;
    elements.cameraFormSubmit.removeAttribute("aria-busy");
  }
}

async function removeCamera(cameraId) {
  const camera = cameras.find((item) => item.id === cameraId);
  if (!camera || !window.confirm(`Remover a câmera "${camera.name}"?`)) return;

  const button = cameraCards
    .get(cameraId)
    ?.querySelector('[data-action="remove"]');
  if (button) {
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
  }
  try {
    await request(`/api/cameras/${encodeURIComponent(cameraId)}`, {
      method: "DELETE",
    });
    showNotice("Câmera removida.");
  } catch (error) {
    showNotice(`Não foi possível remover a câmera: ${error.message}`, true);
  } finally {
    if (button) {
      button.removeAttribute("aria-busy");
    }
    await refreshCameras();
  }
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) {
    return `${new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 }).format(bytes / 1024)} KB`;
  }
  return `${new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 }).format(bytes / (1024 * 1024))} MB`;
}

function createImageCard(image) {
  const article = document.createElement("article");
  article.className = "gallery-card";

  const link = document.createElement("a");
  link.href = `/imagens/${image.path.split("/").map(encodeURIComponent).join("/")}`;
  link.target = "_blank";
  link.rel = "noopener";
  link.setAttribute("aria-label", `Abrir captura ${image.name}`);

  const preview = document.createElement("img");
  preview.src = link.href;
  preview.alt = `Captura de detecção ${image.name}`;
  preview.width = 640;
  preview.height = 480;
  preview.loading = "lazy";
  preview.decoding = "async";
  link.append(preview);

  const metadata = document.createElement("div");
  metadata.className = "gallery-card-meta";
  const filename = document.createElement("strong");
  filename.textContent = image.name;
  const capturedAt = document.createElement("time");
  capturedAt.dateTime = image.captured_at;
  capturedAt.textContent = new Intl.DateTimeFormat("pt-BR", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(image.captured_at));
  const size = document.createElement("span");
  size.textContent = image.camera_id
    ? `${image.camera_id} · ${formatBytes(image.size_bytes)}`
    : formatBytes(image.size_bytes);
  metadata.append(filename, capturedAt, size);
  article.append(link, metadata);
  return article;
}

function dateBoundary(value, nextDay = false) {
  if (!value) return null;
  const [year, month, day] = value.split("-").map(Number);
  return new Date(year, month - 1, day + Number(nextDay)).toISOString();
}

async function refreshGallery({ resetOffset = false } = {}) {
  if (resetOffset) currentOffset = 0;
  elements.grid.setAttribute("aria-busy", "true");
  elements.message.classList.remove("is-error");
  elements.message.textContent = "Carregando capturas…";

  try {
    const startDate = elements.filterStart.value;
    const endDate = elements.filterEnd.value;
    elements.filterStart.max = endDate;
    elements.filterEnd.min = startDate;
    if (startDate && endDate && startDate > endDate) {
      elements.grid.replaceChildren();
      elements.count.textContent = "0";
      elements.pageLabel.textContent = "Página 1";
      elements.previous.disabled = true;
      elements.next.disabled = true;
      elements.message.textContent = "A data inicial deve ser anterior ou igual à data final.";
      return;
    }

    const query = new URLSearchParams({
      offset: String(currentOffset),
      limit: String(PAGE_QUERY_SIZE),
    });
    const start = dateBoundary(startDate);
    const end = dateBoundary(endDate, true);
    if (start) query.set("start", start);
    if (end) query.set("end", end);
    if (elements.filterCamera.value) {
      query.set("camera_id", elements.filterCamera.value);
    }
    const response = await request(`/api/imagens?${query.toString()}`);
    const page = await response.json();
    const hasMore = page.items.length > PAGE_SIZE;
    const visibleItems = page.items.slice(0, PAGE_SIZE);
    totalImages = currentOffset + visibleItems.length + (hasMore ? 1 : 0);
    elements.count.textContent = `${new Intl.NumberFormat("pt-BR").format(totalImages)}${hasMore ? "+" : ""}`;
    elements.grid.replaceChildren();

    if (visibleItems.length === 0) {
      const empty = makeElement("div", "gallery-empty");
      const copy = document.createElement("div");
      copy.append(
        makeElement("strong", "", "Nenhuma captura por aqui"),
        makeElement("span", "", "As imagens detectadas aparecerão nesta galeria."),
      );
      empty.append(copy);
      elements.grid.append(empty);
      elements.message.textContent = "";
    } else {
      const fragment = document.createDocumentFragment();
      visibleItems.forEach((image) => fragment.append(createImageCard(image)));
      elements.grid.append(fragment);
      elements.message.textContent = "";
    }

    elements.pageLabel.textContent = `Página ${Math.floor(currentOffset / PAGE_SIZE) + 1}`;
    elements.previous.disabled = currentOffset === 0;
    elements.next.disabled = !hasMore;
  } catch (error) {
    elements.grid.replaceChildren();
    elements.message.textContent = `Não foi possível carregar a galeria: ${error.message}`;
    elements.message.classList.add("is-error");
  } finally {
    elements.grid.setAttribute("aria-busy", "false");
  }
}

elements.refresh.addEventListener("click", () => refreshGallery({ resetOffset: true }));
elements.addCameraOpen.addEventListener("click", () => openCameraForm());
elements.cameraFormCancel.addEventListener("click", closeCameraForm);
elements.cameraSourceType.addEventListener("change", updateCameraSourceFields);
elements.cameraForm.addEventListener("submit", addCamera);
elements.filterCamera.addEventListener("change", () =>
  refreshGallery({ resetOffset: true }),
);
elements.filterStart.addEventListener("change", () =>
  refreshGallery({ resetOffset: true }),
);
elements.filterEnd.addEventListener("change", () =>
  refreshGallery({ resetOffset: true }),
);
elements.imageDirectoryForm.addEventListener("submit", updateImageDirectory);

elements.clearFilter.addEventListener("click", () => {
  elements.filterCamera.value = "";
  elements.filterStart.value = "";
  elements.filterEnd.value = "";
  refreshGallery({ resetOffset: true });
});
elements.previous.addEventListener("click", () => {
  currentOffset = Math.max(0, currentOffset - PAGE_SIZE);
  refreshGallery();
});
elements.next.addEventListener("click", () => {
  currentOffset += PAGE_SIZE;
  refreshGallery();
});

updateClock();
updateCameraSourceFields();
window.setInterval(updateClock, 1000);
void refreshCameras();
void refreshImageDirectory();
void refreshGallery();
window.setInterval(refreshCameras, 2500);
window.setInterval(() => refreshGallery(), 15000);
