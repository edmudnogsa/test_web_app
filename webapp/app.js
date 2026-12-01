(() => {
  "use strict";

  const status = document.getElementById("status");
  const button = document.getElementById("locate");
  const maxApp = window.WebApp || window.MaxWebApp || null;
  function setStatus(message) {
    status.textContent = message;
  }

  async function shareCoordinates(latitude, longitude) {
    const payload = `${latitude.toFixed(6)}, ${longitude.toFixed(6)}`;
    if (!maxApp || typeof maxApp.shareMaxContent !== "function") {
      setStatus(`Координаты определены: ${payload}. Эта версия MAX не поддерживает отправку через окно MAX. Вернитесь в чат бота, скопируйте координаты и отправьте сообщением.`);
      button.disabled = false;
      button.textContent = "Определить ещё раз";
      return;
    }

    try {
      await maxApp.shareMaxContent({ text: payload });
      setStatus("Открылось окно MAX «Поделиться». Выберите чат с ботом, чтобы отправить координаты.");
      button.disabled = false;
      button.textContent = "Определить ещё раз";
    } catch (error) {
      console.error("MAX shareMaxContent failed", error);
      setStatus(`Координаты определены: ${payload}, но MAX не открыл отправку. Вернитесь в чат бота или попробуйте ещё раз.`);
      button.disabled = false;
      button.textContent = "Определить ещё раз";
    }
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
      ({ coords }) => { void shareCoordinates(coords.latitude, coords.longitude); },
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
