/* 蜂巢脾蜜检 · 蜂群册 */
(function () {
  const api = "/api/hives";
  const title = "蜂群册";
  async function refresh() {
    const rows = await WX.get(api);
    WX.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "hive_no", "registration_badge", "can_open_harvest", "can_refract", "status", "note"]);
    const sum = await WX.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    const box = document.getElementById("badge-box");
    if (box) {
      const drafts = (rows.items || []).filter((r) => !r.registered);
      box.innerHTML = drafts.length
        ? drafts.map((r) => `<p class="muted">${r.hive_no} · <span class="chip warn">${r.registration_badge}</span> · 开班${r.can_open_harvest ? "可" : "禁"} · 折射${r.can_refract ? "可" : "禁（" + (r.refract_block_code || "") + "）"}</p>`).join("")
        : '<span class="chip ok">全部已建档</span>';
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
        WX.flash((ex && ex.code === "REGISTERED_NO_ROLLBACK" ? "建档蜂群禁回刷草稿；" : "") + ex, true);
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
