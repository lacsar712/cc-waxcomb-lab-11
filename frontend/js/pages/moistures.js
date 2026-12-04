/* 蜂巢脾蜜检 · 水分折射 */
(function () {
  const api = "/api/moistures";
  const title = "水分折射";
  const CODE_TEXT = {
    DRAFT_HIVE_NO_REFRACT: "草稿蜂群禁开水分折射",
    MISSING_HIVE_NO_REFRACT: "蜂群未建档禁开水分折射",
    SINGLE_TRACK: "同群折射单轨，已有正式测次",
    REGISTERED_NO_ROLLBACK: "建档蜂群禁回刷草稿"
  };
  async function refresh() {
    const rows = await WX.get(api);
    WX.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "hive_no", "hive_status", "block_code", "status", "note"]);
    const sum = await WX.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    const box = document.getElementById("block-box");
    if (box) {
      const blocked = (rows.items || []).filter((r) => r.block_code);
      box.innerHTML = blocked.length
        ? blocked.map((r) => `<p class="muted">${r.refract_no || r.id} · 班次 ${r.shift_no} · 蜂群 ${r.hive_no || "—"}（${r.hive_status || "未建档"}）· <span class="chip warn">${r.block_code}</span> ${r.block_reason || CODE_TEXT[r.block_code] || ""}；详情只读，禁落测次</p>`).join("")
        : '<span class="chip ok">无草稿折射行</span>';
    }
  }
  function bind() {
    WX.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => WX.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await WX.post(api, body);
        WX.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) {
        WX.flash(CODE_TEXT[ex.code] || ex, true);
      }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const shift = document.getElementById("cross-shift").value.trim();
        const out = await WX.get("/api/gate/snapshot?shift_no=" + encodeURIComponent(shift));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        const readyBox = document.getElementById("readiness-box");
        if (readyBox) WX.renderReadiness(readyBox, out.readiness);
      } catch (ex) {
        WX.flash(ex, true);
      }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try {
        await WX.boot(title);
        await refresh();
      } catch (e) {
        WX.flash(e, true);
      }
    }, 50);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
