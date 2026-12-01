(() => {
  "use strict";

  const status = document.getElementById("status");
  const button = document.getElementById("locate");
  const maxApp = window.WebApp || window.MaxWebApp || null;

  function setStatus(message) {
    status.textContent = message;
  }

  function openChatAndSend(text) {
    if (maxApp && typeof maxApp.sendText === "function") {
      maxApp.sendText(text);
      setStatus("Координаты переданы боту. Можно вернуться в чат.");
      return true;
    }

    // Some MAX clients expose only the documented bridge event API.
    if (maxApp && typeof maxApp.emit === "function") {
      try {
        maxApp.emit("web_app_data_send", { data: text });
        setStatus("Координаты переданы боту. Можно вернуться в чат.");
        return true;
      } catch (error) {
        console.warn("MAX bridge send event failed", error);
      }
    }
    return false;
  }

  function sendCoordinates(latitude, longitude) {
    const payload = `${latitude.toFixed(6)}, ${longitude.toFixed(6)}`;
    if (!openChatAndSend(payload)) {
      setStatus(`Координаты определены: ${payload}. Не удалось автоматически вернуть их в чат MAX. Откройте чат бота и вставьте координаты.`);
      return;
    }
    button.disabled = false;
    button.textContent = "Готово";
  }

  button.addEventListener("click", () => {
    if (!navigator.geolocation) {
      setStatus("Этот браузер не предоставляет геолокацию. Проверьте разрешение на доступ к местоположению.");
      return;
    }

    button.disabled = true;
    button.textContent = "Определяем…";
    setStatus("Ожидаем разрешение браузера на геолокацию…");

    navigator.geolocation.getCurrentPosition(
      ({ coords }) => sendCoordinates(coords.latitude, coords.longitude),
      (error) => {
        const messages = {
          1: "Доступ к геопозиции запрещён. Разрешите его для MAX в настройках браузера и повторите.",
          2: "Не удалось определить местоположение. Проверьте GPS и попробуйте снова.",
          3: "Определение местоположения заняло слишком долго. Попробуйте ещё раз.",
        };
        setStatus(messages[error.code] || "Ошибка геолокации. Попробуйте ещё раз.");
        button.disabled = false;
        button.textContent = "Повторить";
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 },
    );
  });

  if (maxApp && typeof maxApp.ready === "function") maxApp.ready();
})();
