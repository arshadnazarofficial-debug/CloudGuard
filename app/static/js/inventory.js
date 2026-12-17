(function () {
  const resources = window.INITIAL_INVENTORY || [];
  const tbody = document.getElementById("inv-table-body");
  const emptyState = document.getElementById("inv-empty-state");
  const countBadge = document.getElementById("inv-count-badge");

  const searchInput = document.getElementById("inv-search");
  const filterService = document.getElementById("inv-filter-service");
  const filterType = document.getElementById("inv-filter-type");
  const filterRegion = document.getElementById("inv-filter-region");
  const filterStatus = document.getElementById("inv-filter-status");
  const filterCost = document.getElementById("inv-filter-cost");

  const drawer = document.getElementById("resource-drawer");
  const backdrop = document.getElementById("resource-drawer-backdrop");
  const drawerClose = document.getElementById("drawer-close-btn");
  const drawerTitle = document.getElementById("drawer-title");
  const drawerSubtitle = document.getElementById("drawer-subtitle");
  const drawerBody = document.getElementById("drawer-body");

  let sortKey = "service";
  let sortAsc = true;

  function esc(str) {
    const div = document.createElement("div");
    div.textContent = str == null ? "" : String(str);
    return div.innerHTML;
  }

  function statusBadgeHtml(status) {
    if (status === "Healthy") {
      return '<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-emerald-50 text-[#16A34A] border border-emerald-200"><span class="w-1.5 h-1.5 rounded-full bg-[#16A34A]"></span>Healthy</span>';
    }
    if (status === "Attention") {
      return '<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-amber-50 text-[#D97706] border border-amber-200"><span class="w-1.5 h-1.5 rounded-full bg-[#D97706]"></span>Attention</span>';
    }
    if (status === "Idle") {
      return '<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-red-50 text-[#DC2626] border border-red-200"><span class="w-1.5 h-1.5 rounded-full bg-[#DC2626]"></span>Idle</span>';
    }
    return `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-slate-100 text-slate-600 border border-slate-200"><span class="w-1.5 h-1.5 rounded-full bg-slate-400"></span>${esc(status)}</span>`;
  }

  function openDrawer(resource) {
    drawerTitle.textContent = resource.resource_name;
    drawerSubtitle.textContent = `${resource.resource_type} · ${resource.resource_id}`;

    const tagsEntries = Object.entries(resource.tags || {});
    const metaEntries = Object.entries(resource.metadata || {});
    const recs = resource.recommendations || [];

    const costStr =
      resource.estimated_monthly_cost !== null && resource.estimated_monthly_cost !== undefined
        ? `$${Number(resource.estimated_monthly_cost).toFixed(2)}/mo`
        : "Not directly priced";

    drawerBody.innerHTML = `
      <div class="grid grid-cols-2 gap-3 p-3.5 rounded-md bg-slate-50 border border-slate-200">
        <div>
          <div class="text-[11px] text-slate-500">Status</div>
          <div class="mt-1">${statusBadgeHtml(resource.status)}</div>
        </div>
        <div>
          <div class="text-[11px] text-slate-500">AWS Region</div>
          <div class="mt-1 font-mono-tech font-medium text-slate-900">${esc(resource.region)}</div>
        </div>
        <div>
          <div class="text-[11px] text-slate-500">Raw State</div>
          <div class="mt-1 font-mono-tech text-slate-800">${esc(resource.raw_state)}</div>
        </div>
        <div>
          <div class="text-[11px] text-slate-500">Cost Classification</div>
          <div class="mt-1 font-medium text-slate-800">${esc(resource.cost_classification)}</div>
        </div>
        <div class="col-span-2 pt-2 border-t border-slate-200 flex items-center justify-between">
          <span class="text-[11px] text-slate-500">Est. Cost (${esc(resource.cost_basis || "N/A")})</span>
          <span class="font-mono-tech font-semibold text-slate-900">${esc(costStr)}</span>
        </div>
      </div>

      <div>
        <h3 class="text-xs font-semibold text-slate-900 uppercase tracking-wider mb-2">Optimization Recommendations (${recs.length})</h3>
        ${
          recs.length
            ? recs.map(r => `
              <div class="p-3 rounded-md border border-amber-200 bg-amber-50/50 space-y-1.5 mb-2">
                <div class="flex items-center justify-between gap-2">
                  <span class="font-semibold text-slate-900">${esc(r.title)}</span>
                  <span class="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-white border border-amber-200 text-[#D97706]">${esc(r.priority)}</span>
                </div>
                <p class="text-slate-600">${esc(r.reason)}</p>
                <p class="text-slate-800"><strong>Suggested action:</strong> ${esc(r.suggested_action)}</p>
              </div>
            `).join("")
            : '<p class="text-slate-500">No active optimization flags for this resource.</p>'
        }
      </div>

      <div>
        <h3 class="text-xs font-semibold text-slate-900 uppercase tracking-wider mb-2">Technical Attributes</h3>
        <div class="border border-slate-200 rounded-md divide-y divide-slate-100">
          ${
            metaEntries.length
              ? metaEntries.map(([k, v]) => `
                <div class="px-3 py-2 flex items-center justify-between gap-3">
                  <span class="text-slate-500 font-mono-tech">${esc(k)}</span>
                  <span class="text-slate-900 font-mono-tech text-right break-all">${esc(v === null ? "—" : v)}</span>
                </div>
              `).join("")
              : '<div class="px-3 py-2 text-slate-500">No additional metadata recorded.</div>'
          }
        </div>
      </div>

      <div>
        <h3 class="text-xs font-semibold text-slate-900 uppercase tracking-wider mb-2">AWS Tags</h3>
        ${
          tagsEntries.length
            ? `<div class="flex flex-wrap gap-1.5">${tagsEntries.map(([k, v]) => `<span class="px-2 py-1 rounded bg-slate-100 border border-slate-200 font-mono-tech text-[11px] text-slate-700">${esc(k)}=${esc(v)}</span>`).join("")}</div>`
            : '<p class="text-slate-500">No tags attached.</p>'
        }
      </div>
    `;

    backdrop.classList.remove("hidden");
    drawer.classList.remove("translate-x-full");
  }

  function closeDrawer() {
    backdrop.classList.add("hidden");
    drawer.classList.add("translate-x-full");
  }

  drawerClose?.addEventListener("click", closeDrawer);
  backdrop?.addEventListener("click", closeDrawer);

  function render() {
    const q = (searchInput?.value || "").trim().toLowerCase();
    const svc = filterService?.value || "all";
    const typ = filterType?.value || "all";
    const reg = filterRegion?.value || "all";
    const st = filterStatus?.value || "all";
    const cc = filterCost?.value || "all";

    let filtered = resources.filter(r => {
      if (svc !== "all" && r.service !== svc) return false;
      if (typ !== "all" && r.resource_type !== typ) return false;
      if (reg !== "all" && r.region !== reg) return false;
      if (st !== "all" && r.status !== st) return false;
      if (cc !== "all" && r.cost_classification !== cc) return false;
      if (q) {
        const tagBlob = JSON.stringify(r.tags || {}).toLowerCase();
        const hit =
          r.resource_name.toLowerCase().includes(q) ||
          r.resource_id.toLowerCase().includes(q) ||
          r.resource_type.toLowerCase().includes(q) ||
          tagBlob.includes(q);
        if (!hit) return false;
      }
      return true;
    });

    filtered.sort((a, b) => {
      const av = String(a[sortKey] || "").toLowerCase();
      const bv = String(b[sortKey] || "").toLowerCase();
      if (av < bv) return sortAsc ? -1 : 1;
      if (av > bv) return sortAsc ? 1 : -1;
      return 0;
    });

    countBadge.textContent = `${filtered.length} resource${filtered.length === 1 ? "" : "s"}`;

    if (!filtered.length) {
      tbody.innerHTML = "";
      emptyState.classList.remove("hidden");
      return;
    }

    emptyState.classList.add("hidden");
    tbody.innerHTML = filtered
      .map((r, idx) => {
        const recCount = (r.recommendations || []).length;
        const recCell = recCount
          ? `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-amber-50 text-[#D97706] border border-amber-200">${recCount} flag${recCount > 1 ? "s" : ""}</span>`
          : '<span class="text-slate-400">None</span>';

        return `
          <tr data-idx="${idx}" class="hover:bg-slate-50 cursor-pointer transition-colors">
            <td class="px-4 py-3 font-medium text-slate-900">${esc(r.resource_name)}</td>
            <td class="px-4 py-3 text-slate-600">${esc(r.resource_type)}</td>
            <td class="px-4 py-3 font-mono-tech text-slate-700">${esc(r.resource_id)}</td>
            <td class="px-4 py-3 font-mono-tech text-slate-600">${esc(r.region)}</td>
            <td class="px-4 py-3">${statusBadgeHtml(r.status)}</td>
            <td class="px-4 py-3 text-slate-700">${esc(r.cost_classification)}</td>
            <td class="px-4 py-3">${recCell}</td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll("tr").forEach((tr) => {
      tr.addEventListener("click", () => {
        const item = filtered[Number(tr.getAttribute("data-idx"))];
        if (item) openDrawer(item);
      });
    });
  }

  document.querySelectorAll("[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.getAttribute("data-sort");
      if (sortKey === key) {
        sortAsc = !sortAsc;
      } else {
        sortKey = key;
        sortAsc = true;
      }
      render();
    });
  });

  [searchInput, filterService, filterType, filterRegion, filterStatus, filterCost].forEach((el) => {
    el?.addEventListener("input", render);
    el?.addEventListener("change", render);
  });

  render();
})();
