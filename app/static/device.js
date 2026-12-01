// Link login: ask the board every few seconds whether the user has approved. Runs only while this page is open,
// and stops at approval, at an error, or when the code expires.
(function () {
  const box = document.getElementById("device");
  if (!box) return;
  const status = document.getElementById("status");
  const every = Math.max(5, +box.dataset.interval || 5) * 1000;
  const expires = +box.dataset.expires * 1000;
  let stopped = false;

  function poll() {
    if (stopped) return;
    if (Date.now() > expires) { status.textContent = "The code has expired. Go back to Settings and start again."; return; }
    const body = new URLSearchParams({ lid: box.dataset.lid, csrf: box.dataset.csrf });
    fetch("/settings/" + encodeURIComponent(box.dataset.acc) + "/device-login/poll", { method: "POST", body: body })
      .then((r) => r.json())
      .then((d) => {
        if (d.status === "done") { stopped = true; status.textContent = "Logged in."; location.href = d.next; }
        else if (d.status === "error") { stopped = true; status.textContent = d.message; status.className = "error"; }
        else setTimeout(poll, every);
      })
      .catch(() => setTimeout(poll, every));
  }
  setTimeout(poll, every);
})();
