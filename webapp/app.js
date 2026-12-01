(() => {
  "use strict";

  const status = document.getElementById("status");
  const button = document.getElementById("locate");
  const maxApp = window.WebApp || null;
  const startupData = maxApp?.initDataUnsafe || {};
  const chatContext = startupData.chat || null;
  let lastCoordinates = null;

  function setStatus(message) {
    status.textContent = message;
  }

  function setBusy(isBusy) {
    button.disabled = isBusy;
    button.textContent = isBusy ? "Определяем…" : "Определить моё местоположение";
  }

  async function shareCoordinates() {
    if (!lastCoordinates) return;
    if (!maxApp || typeof maxApp.shareMaxContent !== "function") {
      setStatus("Геопозиция определена, но MAX Bridge недоступен. Откройте мини-приложение из чата MAX и попробуйте снова.");
      return;
    }

    const payload = `${lastCoordinates.latitude.toFixed(6)}, ${lastCoordinates.longitude.toFixed(6)}`;
    try {
      const result = await maxApp.shareMaxContent({ text: payload });
      if (result?.status === "shared") {
        setStatus("MAX открыл окно отправки. Подтвердите отправку сообщения в чат бота.");
      } else {
        setStatus("Отправка отменена. Нажмите кнопку, чтобы повторить.");
      }
    } catch (error) {
      console.error("MAX shareMaxContent failed", error);
      setStatus("MAX не открыл отправку координат. Убедитесь, что приложение запущено из MAX, и попробуйте ещё раз.");
    }
    setBusy(false);
  }

  function onLocationSuccess(position) {
    lastCoordinates = {
      latitude: position.coords.latitude,
      longitude: position.coords.longitude,
    };
    void shareCoordinates();
  }

  button.addEventListener("click", () => {
    if (!navigator.geolocation) {
      setStatus("Этот браузер не предоставляет геолокацию. Проверьте разрешение на доступ к местоположению.");
      return;
    }

    if (lastCoordinates) {
      void shareCoordinates();
      return;
    }

    setBusy(true);
    setStatus("Ожидаем разрешение браузера на геолокацию…");

    navigator.geolocation.getCurrentPosition(
      onLocationSuccess,
      (error) => {
        const messages = {
          1: "Доступ к геопозиции запрещён. Разрешите его для MAX в настройках браузера и повторите.",
          2: "Не удалось определить местоположение. Проверьте GPS и попробуйте снова.",
          3: "Определение местоположения заняло слишком долго. Попробуйте ещё раз.",
        };
        setStatus(messages[error.code] || "Ошибка геолокации. Попробуйте ещё раз.");
        setBusy(false);
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 },
    );
  });

  if (maxApp && typeof maxApp.ready === "function") maxApp.ready();
})();
