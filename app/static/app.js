const PAGE_SIZE = 12;
const PAGE_QUERY_SIZE = PAGE_SIZE + 1;

const elements = {
  clock: document.querySelector("#clock"),
  connection: document.querySelector("#connection-label"),
  statusDot: document.querySelector("#status-dot"),
  statusLabel: document.querySelector("#status-label"),
  fps: document.querySelector("#fps-value"),
  fpsBar: document.querySelector("#fps-bar"),
  lastDetection: document.querySelector("#last-detection"),
  streamBadge: document.querySelector("#stream-badge"),
  videoFrame: document.querySelector("#video-frame"),
  liveVideo: document.querySelector("#live-video"),
  start: document.querySelector("#start-button"),
  stop: document.querySelector("#stop-button"),
  refresh: document.querySelector("#refresh-button"),
  grid: document.querySelector("#gallery-grid"),
  message: document.querySelector("#gallery-message"),
  count: document.querySelector("#image-count"),
  pageLabel: document.querySelector("#page-label"),
  previous: document.querySelector("#previous-page"),
  next: document.querySelector("#next-page"),
  filterStart: document.querySelector("#filter-start"),
  filterEnd: document.querySelector("#filter-end"),
  clearFilter: document.querySelector("#clear-filter"),
  notice: document.querySelector("#notice"),
};

let currentOffset = 0;
let totalImages = 0;
let notificationTimer;

function updateClock() {
  elements.clock.textContent = new Intl.DateTimeFormat("pt-BR", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(new Date());
}

function showNotice(message, isError = false) {
  window.clearTimeout(notificationTimer);
  elements.notice.textContent = message;
  elements.notice.classList.toggle("is-error", isError);
  elements.notice.classList.add("is-visible");
  notificationTimer = window.setTimeout(() => {
    elements.notice.classList.remove("is-visible");
  }, 4200);
}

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
      if (body.detail) detail = body.detail;
    } catch {
      // Keep the HTTP status message when the response is not JSON.
    }
    throw new Error(detail);
  }
  return response;
}

function setDetectionState(running, error = null) {
  elements.statusLabel.textContent = error ? "Com falha" : running ? "Ativo" : "Parado";
  elements.statusDot.classList.toggle("is-running", running && !error);
  elements.statusDot.classList.toggle("is-error", Boolean(error));
  elements.streamBadge.textContent = running ? "AO VIVO" : "AGUARDANDO";
  elements.streamBadge.classList.toggle("is-live", running);
  document.querySelector(".live-marker").classList.toggle("is-live", running);
  elements.start.disabled = running;
  elements.stop.disabled = !running;
  elements.connection.textContent = error ? "Atenção necessária" : "Serviço conectado";
  document.querySelector(".system-indicator").style.background = error
    ? "var(--danger)"
    : "var(--green)";
  elements.videoFrame.classList.toggle("is-live", running);
  elements.videoFrame.classList.toggle("has-error", Boolean(error));
  if (error) showNotice(`Detecção interrompida: ${error}`, true);
}

async function refreshStatus() {
  try {
    const response = await request("/api/status");
    const status = await response.json();
    setDetectionState(status.running, status.error);
    elements.fps.textContent = Number(status.fps).toFixed(1);
    elements.fpsBar.style.width = `${Math.min(Number(status.fps) / 30, 1) * 100}%`;
    elements.lastDetection.textContent = status.last_detection_at
      ? new Intl.DateTimeFormat("pt-BR", {
          dateStyle: "medium",
          timeStyle: "medium",
        }).format(new Date(status.last_detection_at))
      : "Nenhuma detecção";
  } catch (error) {
    elements.connection.textContent = "Sem conexão";
    elements.statusLabel.textContent = "Indisponível";
    elements.statusDot.classList.remove("is-running");
    elements.statusDot.classList.add("is-error");
    showNotice(error.message, true);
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
  size.textContent = formatBytes(image.size_bytes);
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
    const response = await request(
      `/api/imagens?${query.toString()}`,
    );
    const page = await response.json();
    const hasMore = page.items.length > PAGE_SIZE;
    const visibleItems = page.items.slice(0, PAGE_SIZE);
    totalImages = currentOffset + visibleItems.length + (hasMore ? 1 : 0);
    elements.count.textContent = `${new Intl.NumberFormat("pt-BR").format(totalImages)}${hasMore ? "+" : ""}`;
    elements.grid.replaceChildren();

    if (visibleItems.length === 0) {
      const empty = document.createElement("div");
      empty.className = "gallery-empty";
      const copy = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = "Nenhuma captura por aqui";
      const description = document.createElement("span");
      description.textContent = "As imagens detectadas aparecerão nesta galeria.";
      copy.append(title, description);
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

async function controlDetection(action) {
  const button = action === "iniciar" ? elements.start : elements.stop;
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  try {
    const response = await request(`/api/${action}`, { method: "POST" });
    const result = await response.json();
    setDetectionState(result.running);
    showNotice(result.running ? "Detecção iniciada." : "Detecção parada.");
    if (!result.running) {
      elements.liveVideo.removeAttribute("src");
      elements.videoFrame.classList.remove("is-live");
    } else {
      elements.liveVideo.src = `/video?at=${Date.now()}`;
    }
    await refreshStatus();
  } catch (error) {
    showNotice(`Não foi possível ${action} a detecção: ${error.message}`, true);
  } finally {
    button.removeAttribute("aria-busy");
    await refreshStatus();
  }
}

elements.start.addEventListener("click", () => controlDetection("iniciar"));
elements.stop.addEventListener("click", () => controlDetection("parar"));
elements.refresh.addEventListener("click", () => refreshGallery({ resetOffset: true }));
elements.filterStart.addEventListener("change", () =>
  refreshGallery({ resetOffset: true }),
);
elements.filterEnd.addEventListener("change", () =>
  refreshGallery({ resetOffset: true }),
);
elements.clearFilter.addEventListener("click", () => {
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

elements.liveVideo.addEventListener("load", () => {
  elements.videoFrame.classList.add("is-live");
});
elements.liveVideo.addEventListener("error", () => {
  elements.videoFrame.classList.remove("is-live");
  elements.streamBadge.textContent = "SEM SINAL";
});

updateClock();
window.setInterval(updateClock, 1000);
void refreshStatus();
void refreshGallery();
window.setInterval(refreshStatus, 2500);
window.setInterval(() => refreshGallery(), 15000);
