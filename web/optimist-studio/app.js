(() => {
  const tg = window.Telegram?.WebApp;
  if (tg) {
    tg.ready();
    tg.expand();
  }

  const tabs = [...document.querySelectorAll("[data-tab]")];
  const pages = [...document.querySelectorAll(".page")];

  function openTab(name) {
    tabs.forEach((tab) => tab.classList.toggle("active", tab.dataset.tab === name));
    pages.forEach((page) => page.classList.toggle("active", page.id === `page-${name}`));
    if (tg?.HapticFeedback) tg.HapticFeedback.selectionChanged();
  }

  tabs.forEach((tab) => tab.addEventListener("click", () => openTab(tab.dataset.tab)));
  document.querySelectorAll("[data-open-tab]").forEach((button) => {
    button.addEventListener("click", () => openTab(button.dataset.openTab));
  });

  document.querySelectorAll("[data-persona]").forEach((card) => {
    card.addEventListener("click", () => {
      document.querySelectorAll("[data-persona]").forEach((item) => item.classList.remove("selected"));
      card.classList.add("selected");
      document.getElementById("active-icon").textContent = card.dataset.icon;
      document.getElementById("active-name").textContent = card.dataset.name;
      document.getElementById("active-description").textContent = card.dataset.description;
      if (tg?.HapticFeedback) tg.HapticFeedback.selectionChanged();
    });
  });

  const sliders = [
    ["reaction-rate", "reaction-value"],
    ["sticker-rate", "sticker-value"],
    ["text-rate", "text-value"],
  ];
  sliders.forEach(([inputId, outputId]) => {
    const input = document.getElementById(inputId);
    const output = document.getElementById(outputId);
    input.addEventListener("input", () => {
      output.value = `${input.value}%`;
      output.textContent = `${input.value}%`;
    });
  });

  // Security boundary: when the real backend is connected, send raw initData
  // for server verification. Never read or trust Telegram.WebApp.initDataUnsafe.
  const rawInitData = tg?.initData || "";
  const status = document.getElementById("connection-status");
  status.textContent = rawInitData ? "AUTH READY / DEMO" : "WEB PREVIEW";

  // Prototype intentionally does not persist settings or call the API yet.
  // This avoids implying that local UI changes were saved to the production bot.
  document.querySelectorAll(".switch input").forEach((input) => {
    input.addEventListener("change", () => {
      if (tg?.HapticFeedback) tg.HapticFeedback.selectionChanged();
    });
  });
})();
