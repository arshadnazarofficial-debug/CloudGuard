(function () {
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";

  // Initialize Lucide icons
  if (window.lucide) {
    window.lucide.createIcons();
  }

  // Dark mode initialization & toggle
  const htmlEl = document.documentElement;
  const themeBtn = document.getElementById("theme-toggle-btn");
  if (localStorage.getItem("cg-theme") === "dark") {
    htmlEl.classList.add("dark");
  }
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      htmlEl.classList.toggle("dark");
      localStorage.setItem("cg-theme", htmlEl.classList.contains("dark") ? "dark" : "light");
      window.dispatchEvent(new CustomEvent("cg:theme-changed"));
    });
  }

  // Desktop sidebar collapse & mobile drawer
  const sidebar = document.getElementById("cg-sidebar");
  const collapseBtn = document.getElementById("sidebar-collapse-btn");
  const mobileMenuBtn = document.getElementById("mobile-menu-btn");
  const mobileBackdrop = document.getElementById("mobile-sidebar-backdrop");

  if (sidebar && localStorage.getItem("cg-sidebar-collapsed") === "true") {
    sidebar.classList.add("is-collapsed");
  }

  if (collapseBtn && sidebar) {
    collapseBtn.addEventListener("click", () => {
      sidebar.classList.toggle("is-collapsed");
      localStorage.setItem("cg-sidebar-collapsed", sidebar.classList.contains("is-collapsed"));
    });
  }

  function closeMobileSidebar() {
    if (!sidebar || !mobileBackdrop) return;
    sidebar.classList.add("-translate-x-full");
    mobileBackdrop.classList.add("hidden");
  }

  if (mobileMenuBtn && sidebar && mobileBackdrop) {
    mobileMenuBtn.addEventListener("click", () => {
      sidebar.classList.remove("-translate-x-full");
      mobileBackdrop.classList.remove("hidden");
    });
    mobileBackdrop.addEventListener("click", closeMobileSidebar);
  }

  // Dropdown popovers (notifications & profile)
  function wireDropdown(btnId, menuId) {
    const btn = document.getElementById(btnId);
    const menu = document.getElementById(menuId);
    if (!btn || !menu) return;

    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const wasHidden = menu.classList.contains("hidden");
      document.querySelectorAll("[data-cg-dropdown]").forEach((el) => el.classList.add("hidden"));
      if (wasHidden) menu.classList.remove("hidden");
    });
  }
  wireDropdown("notif-btn", "notif-menu");
  wireDropdown("profile-btn", "profile-menu");
  document.addEventListener("click", () => {
    document.querySelectorAll("[data-cg-dropdown]").forEach((el) => el.classList.add("hidden"));
  });

  // Toast helper
  window.cgToast = function (message, type = "info") {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const palette = {
      success: "border-emerald-200 bg-emerald-50 text-emerald-900",
      warning: "border-amber-200 bg-amber-50 text-amber-900",
      error: "border-red-200 bg-red-50 text-red-900",
      info: "border-sky-200 bg-sky-50 text-sky-900",
    };
    const toast = document.createElement("div");
    toast.className = `px-4 py-2.5 rounded-md border text-sm font-medium shadow-sm transition-opacity ${palette[type] || palette.info}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = "0";
      setTimeout(() => toast.remove(), 250);
    }, 3600);
  };

  // Global Region selector
  const regionSelect = document.getElementById("global-region-select");
  if (regionSelect) {
    regionSelect.addEventListener("change", async () => {
      const region = regionSelect.value;
      try {
        await fetch("/api/region", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify({ region }),
        });
        const url = new URL(window.location.href);
        url.searchParams.set("region", region);
        window.location.href = url.toString();
      } catch (err) {
        window.cgToast("Failed to update region filter.", "error");
      }
    });
  }

  // Global Refresh Resources button
  const refreshBtn = document.getElementById("refresh-resources-btn");
  if (refreshBtn) {
    refreshBtn.addEventListener("click", async () => {
      const icon = refreshBtn.querySelector("[data-lucide='refresh-cw']");
      refreshBtn.disabled = true;
      if (icon) icon.classList.add("animate-spin");

      try {
        const res = await fetch("/api/sync", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
        });
        const data = await res.json();
        if (!res.ok) {
          window.cgToast(data.error || "Resource synchronization failed.", "error");
        } else {
          window.cgToast(data.message || "Resources synchronized.", data.status === "Success" ? "success" : "warning");
          setTimeout(() => window.location.reload(), 650);
        }
      } catch (err) {
        window.cgToast("Network error during resource refresh.", "error");
      } finally {
        refreshBtn.disabled = false;
        if (icon) icon.classList.remove("animate-spin");
      }
    });
  }

  // Format UTC timestamps cleanly
  document.querySelectorAll("[data-utc-ts]").forEach((el) => {
    const raw = el.getAttribute("data-utc-ts");
    if (!raw) return;
    const dt = new Date(raw);
    if (!isNaN(dt.getTime())) {
      el.textContent = dt.toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    }
  });
})();
