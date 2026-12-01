(() => {
  "use strict";

  const KALININGRAD = [54.7104, 20.4522];
  const DEFAULT_ZOOM = 15;
  const MAX_ZOOM = 19;
  const TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

  const statusEl = document.getElementById("status");
  const coordinatesEl = document.getElementById("coordinates");
  const locateButton = document.getElementById("recenter");
  const sendButton = document.getElementById("send");
  const shareNote = document.getElementById("share-note");
  const maxApp = window.WebApp || window.MaxWebApp || null;

  let map;
  let selected = KALININGRAD;
  let hasSelection = false;
  let locating = false;
  let sharing = false;

  function showManualFallback(payload, message) {
    shareNote.textContent = message;
    shareNote.classList.add("fallback-visible");
    shareNote.setAttribute("role", "alert");

    let copyButton = document.getElementById("copy-coordinates");
    if (!copyButton) {
      copyButton = document.createElement("button");
      copyButton.id = "copy-coordinates";
      copyButton.type = "button";
      copyButton.className = "copy-button";
      copyButton.textContent = "Скопировать координаты";
      shareNote.insertAdjacentElement("afterend", copyButton);
      copyButton.addEventListener("click", async () => {
        const text = copyButton.dataset.coordinates || coordinateText();
        if (!text) return;
        try {
          await navigator.clipboard.writeText(text);
          copyButton.textContent = "Скопировано";
        } catch (error) {
          copyButton.textContent = text;
        }
      });
    }
    copyButton.hidden = false;
    copyButton.dataset.coordinates = payload;
  }

  if (maxApp && typeof maxApp.ready === "function") {
    try { maxApp.ready(); } catch (error) { console.warn("MAX Bridge ready() failed", error); }
  }

  function setStatus(message, isError = false) {
    statusEl.textContent = message;
    statusEl.classList.toggle("error", isError);
  }

  function setSelected(latlng) {
    selected = [latlng.lat, latlng.lng];
    hasSelection = true;
    coordinatesEl.textContent = `${selected[0].toFixed(6)}, ${selected[1].toFixed(6)}`;
    sendButton.disabled = false;
    const copyButton = document.getElementById("copy-coordinates");
    if (copyButton) {
      copyButton.dataset.coordinates = `${selected[0].toFixed(6)}, ${selected[1].toFixed(6)}`;
      copyButton.textContent = "Скопировать координаты";
    }
  }

  function updateCenter() {
    if (!map) return;
    setSelected(map.getCenter());
  }

  function initializeMap() {
    if (typeof window.L === "undefined") {
      setStatus("Не удалось загрузить карту. Проверьте подключение и перезагрузите страницу.", true);
      coordinatesEl.textContent = "Карта недоступна";
      return false;
    }

    map = L.map("map", { zoomControl: false, attributionControl: false, preferCanvas: true })
      .setView(KALININGRAD, DEFAULT_ZOOM);
    L.tileLayer(TILE_URL, {
      maxZoom: MAX_ZOOM,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    L.control.zoom({ position: "topright" }).addTo(map);
    L.control.attribution({ position: "bottomright", prefix: false }).addTo(map);
    map.on("moveend", updateCenter);
    map.on("load", updateCenter);
    map.whenReady(() => {
      updateCenter();
      setStatus("Карта готова. Определяем ваше местоположение…");
      locateUser({ initial: true });
    });
    window.addEventListener("resize", () => map && map.invalidateSize({ pan: false }));
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && map) setTimeout(() => map.invalidateSize({ pan: false }), 150);
    });
    return true;
  }

  function locateUser({ initial = false } = {}) {
    if (!map) {
      setStatus("Карта ещё загружается. Попробуйте снова через несколько секунд.", true);
      return;
    }
    if (!navigator.geolocation) {
      setStatus("Браузер не поддерживает геолокацию. Передвиньте карту вручную.", true);
      if (!hasSelection) updateCenter();
      return;
    }
    if (locating) return;

    locating = true;
    locateButton.disabled = true;
    if (initial) setStatus("Запросили доступ к местоположению. Разрешите его в браузере или MAX.");
    else setStatus("Определяем ваше местоположение…");

    try {
      navigator.geolocation.getCurrentPosition(
        (position) => {
          locating = false;
          locateButton.disabled = false;
          const lat = Number(position.coords.latitude);
          const lon = Number(position.coords.longitude);
          if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) {
            setStatus("Получены некорректные координаты. Передвиньте карту вручную.", true);
            return;
          }
          map.setView([lat, lon], Math.max(map.getZoom(), DEFAULT_ZOOM), { animate: true });
          setSelected({ lat, lng: lon });
          setStatus("Метка установлена на вашем местоположении. При необходимости передвиньте карту.");
        },
        (error) => {
          locating = false;
          locateButton.disabled = false;
          const reason = error.code === 1
            ? "Доступ к геолокации запрещён. Разрешите его или передвиньте карту вручную."
            : error.code === 3
              ? "Не дождались координат. Попробуйте ещё раз или передвиньте карту вручную."
              : "Не удалось определить координаты. Передвиньте карту вручную или нажмите ◎ ещё раз.";
          setStatus(reason, true);
          if (!hasSelection) updateCenter();
        },
        { enableHighAccuracy: true, timeout: 12000, maximumAge: 30000 },
      );
    } catch (error) {
      locating = false;
      locateButton.disabled = false;
      setStatus("Не удалось запросить геолокацию. Передвиньте карту вручную.", true);
      console.warn("Geolocation request failed", error);
    }
  }

  function coordinateText() {
    if (!hasSelection || !selected.every(Number.isFinite)) return null;
    return `${selected[0].toFixed(6)}, ${selected[1].toFixed(6)}`;
  }

  async function shareCoordinates() {
    const payload = coordinateText();
    if (!payload) {
      setStatus("Сначала выберите точку на карте.", true);
      return;
    }
    if (!maxApp || typeof maxApp.shareMaxContent !== "function") {
      setStatus("В этом клиенте MAX нет функции отправки из мини-приложения. Скопируйте координаты и отправьте их боту сообщением.", true);
      showManualFallback(payload, `Координаты: ${payload}`);
      return;
    }
    if (sharing) return;

    sharing = true;
    sendButton.disabled = true;
    setStatus("Открываем отправку координат в MAX…");
    try {
      const result = await maxApp.shareMaxContent({ text: payload });
      if (result && (result.status === "cancelled" || result.status === "canceled")) {
        setStatus("Отправка отменена. Можно выбрать точку и повторить.");
      } else {
        setStatus("Проверьте окно MAX: выберите чат с ботом и подтвердите отправку.");
      }
    } catch (error) {
      console.warn("MAX share failed", error);
      setStatus("Не удалось открыть отправку. Скопируйте координаты и отправьте их боту сообщением.", true);
      showManualFallback(payload, `Координаты: ${payload}`);
    } finally {
      sharing = false;
      sendButton.disabled = !hasSelection;
    }
  }

  locateButton.addEventListener("click", () => locateUser());
  sendButton.addEventListener("click", shareCoordinates);
  initializeMap();
})();
