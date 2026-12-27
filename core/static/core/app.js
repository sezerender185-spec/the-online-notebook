(function () {
  "use strict";

  var menuButton = document.getElementById("menu-btn");
  var sidebar = document.getElementById("sidebar");
  if (menuButton && sidebar) {
    menuButton.addEventListener("click", function () {
      var open = sidebar.classList.toggle("open");
      menuButton.setAttribute("aria-expanded", String(open));
    });
  }

  // Geri alınamayan işlemler için onay (editörün gönderim dinleyicisinden önce çalışmalı).
  document.addEventListener("submit", function (event) {
    var message = event.target.getAttribute("data-confirm");
    if (message && !window.confirm(message)) event.preventDefault();
  });

  // Bildirim sayacı: zamanı gelen hatırlatma sayfayı yenilemeden görünsün.
  var badge = document.getElementById("unread-badge");
  if (badge) {
    window.setInterval(function () {
      window.fetch(badge.dataset.url, { credentials: "same-origin" })
        .then(function (response) { return response.ok && !response.redirected ? response.json() : null; })
        .then(function (data) {
          if (!data) return;
          badge.textContent = data.unread;
          badge.hidden = data.unread === 0;
        })
        .catch(function () {});
    }, 20000);
  }

  var editorElement = document.getElementById("editor");
  if (!editorElement) return;

  var titleInput = document.getElementById("title");
  var statusElement = document.getElementById("save-status");
  var readOnly = editorElement.dataset.readonly === "1";
  var saveUrl = editorElement.dataset.saveUrl;
  var revision = Number(editorElement.dataset.revision);
  var csrfToken = document.querySelector('meta[name="csrf-token"]').content;
  var initialHtml = JSON.parse(document.getElementById("note-content").textContent || '""');

  var quill = null;
  var dirty = false;
  var blocked = false;
  var leaving = false;
  var timer = null;
  var inFlight = null;

  if (window.Quill) {
    quill = new window.Quill(editorElement, {
      theme: "snow",
      readOnly: readOnly,
      placeholder: readOnly ? "" : "Yazmaya başla…",
      modules: {
        toolbar: readOnly ? false : [
          [{ header: [1, 2, 3, false] }],
          ["bold", "italic", "underline", "strike"],
          [{ list: "ordered" }, { list: "bullet" }, { list: "check" }],
          ["blockquote", "code-block", "link"],
          ["clean"]
        ]
      }
    });
    quill.setContents(quill.clipboard.convert({ html: initialHtml }), "silent");
    quill.history.clear();
    quill.on("text-change", function (delta, previous, source) {
      if (source === "user") changed();
    });
  } else {
    // Editör kütüphanesi yüklenemezse (internet yoksa) sade düzenleme alanı kullanılır.
    editorElement.classList.add("plain");
    editorElement.innerHTML = initialHtml;
    if (!readOnly) {
      editorElement.contentEditable = "true";
      editorElement.addEventListener("input", changed);
    }
  }

  function currentHtml() {
    if (!quill) return editorElement.innerHTML;
    var empty = quill.getText().trim() === "" && !quill.root.querySelector("li");
    return empty ? "" : quill.root.innerHTML;
  }

  function setStatus(text, kind) {
    statusElement.textContent = text;
    statusElement.dataset.kind = kind || "";
  }

  function changed() {
    if (readOnly || blocked) return;
    dirty = true;
    setStatus("Kaydediliyor…");
    window.clearTimeout(timer);
    timer = window.setTimeout(save, 800);
  }

  function updateCard(data) {
    var card = document.querySelector('.card[data-note-id="' + editorElement.dataset.noteId + '"]');
    if (!card) return;
    card.querySelector(".js-title").textContent = data.title;
    card.querySelector(".js-snippet").textContent = data.snippet;
    card.querySelector(".js-updated").textContent = data.updated;
  }

  // Aynı anda yalnızca bir kayıt isteği gönderilir.
  function save() {
    window.clearTimeout(timer);
    if (inFlight) return inFlight;
    if (!dirty || blocked) return Promise.resolve();
    dirty = false;
    var failed = false;
    var body = JSON.stringify({ title: titleInput.value, content: currentHtml(), revision: revision });
    inFlight = window.fetch(saveUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
      body: body
    }).then(function (response) {
      if (response.redirected) {
        blocked = true;
        dirty = true;
        setStatus("Oturumun kapanmış. Metni kopyalayıp yeniden giriş yap.", "error");
        return null;
      }
      if (response.status === 409) {
        blocked = true;
        dirty = true;
        setStatus("Bu not başka bir yerde değişti. Metnini kopyalayıp sayfayı yenile.", "error");
        return null;
      }
      if (!response.ok) throw new Error(String(response.status));
      return response.json();
    }).then(function (data) {
      if (!data) return;
      revision = data.revision;
      updateCard(data);
      if (!dirty) setStatus("Kaydedildi", "ok");
    }).catch(function () {
      failed = true;
      dirty = true;
      setStatus("Kaydedilemedi. Tekrar denenecek.", "error");
    }).finally(function () {
      inFlight = null;
      if (dirty && !blocked) timer = window.setTimeout(save, failed ? 3000 : 400);
    });
    return inFlight;
  }

  // Sayfadan ayrılmadan önce bekleyen değişikliği kaydeder.
  async function flush() {
    if (inFlight) await inFlight;
    if (dirty && !blocked) await save();
    return !dirty;
  }

  function leaveAfterSaving(proceed) {
    flush().then(function (saved) {
      if (saved || window.confirm("Son değişiklik kaydedilemedi. Yine de devam edilsin mi?")) {
        leaving = true;
        proceed();
      }
    });
  }

  if (!readOnly) {
    titleInput.addEventListener("input", changed);
  }
  titleInput.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      if (quill) quill.focus(); else editorElement.focus();
    }
  });

  document.addEventListener("click", function (event) {
    var link = event.target.closest("a[href]");
    if (!link || event.defaultPrevented || !(dirty || inFlight)) return;
    if (event.ctrlKey || event.metaKey || event.shiftKey || link.target === "_blank") return;
    if (link.closest(".ql-editor, .ql-tooltip")) return;
    event.preventDefault();
    leaveAfterSaving(function () { window.location.href = link.href; });
  });

  document.addEventListener("submit", function (event) {
    if (event.defaultPrevented || !(dirty || inFlight)) return;
    var form = event.target;
    event.preventDefault();
    leaveAfterSaving(function () { form.submit(); });
  });

  document.addEventListener("keydown", function (event) {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
      event.preventDefault();
      save();
    }
  });

  window.addEventListener("beforeunload", function (event) {
    if ((dirty || inFlight) && !leaving) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
})();
