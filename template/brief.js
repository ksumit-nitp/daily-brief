(function () {
  var day = document.body.getAttribute("data-day");

  function storageKey(key) {
    return "daily-brief:" + day + ":" + key;
  }

  function syncAllDone() {
    var todos = document.querySelectorAll(".todo");
    var message = document.querySelector(".all-done");
    if (!message || !todos.length) return;
    var open = Array.prototype.some.call(todos, function (todo) {
      return !todo.classList.contains("done");
    });
    message.hidden = open;
  }

  document.querySelectorAll(".todo").forEach(function (todo) {
    var key = storageKey(todo.getAttribute("data-key"));
    var box = todo.querySelector("input[type=checkbox]");
    try {
      if (localStorage.getItem(key) === "1") {
        box.checked = true;
        todo.classList.add("done");
      }
    } catch (error) {
      // The brief can be opened from a file with storage disabled.
    }
    box.addEventListener("change", function () {
      todo.classList.toggle("done", box.checked);
      try {
        if (box.checked) localStorage.setItem(key, "1");
        else localStorage.removeItem(key);
      } catch (error) {
        // Keep the checkbox usable for the current page.
      }
      syncAllDone();
    });
  });
  syncAllDone();

  function copyWithSelection(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    var copied = false;
    try {
      copied = document.execCommand("copy");
    } catch (error) {
      copied = false;
    }
    document.body.removeChild(area);
    return copied;
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).then(
        function () { return true; },
        function () { return copyWithSelection(text); }
      );
    }
    return Promise.resolve(copyWithSelection(text));
  }

  document.querySelectorAll(".copy").forEach(function (button) {
    var label = button.textContent;
    var reset;
    button.addEventListener("click", function () {
      copyText(button.getAttribute("data-prompt")).then(function (copied) {
        button.textContent = copied ? "Copied" : "Copy failed";
        clearTimeout(reset);
        reset = setTimeout(function () { button.textContent = label; }, 1500);
      });
    });
  });

  var folds = Array.prototype.slice.call(document.querySelectorAll(".more, .project"));
  var expand = document.querySelector(".expand");

  function allOpen() {
    return folds.every(function (fold) { return fold.open; });
  }

  function labelExpand() {
    expand.textContent = allOpen() ? "Collapse all" : "Expand all";
  }

  function setAll(open) {
    folds.forEach(function (fold) { fold.open = open; });
    labelExpand();
  }

  if (expand && folds.length) {
    expand.hidden = false;
    expand.addEventListener("click", function () { setAll(!allOpen()); });
    folds.forEach(function (fold) { fold.addEventListener("toggle", labelExpand); });
    if (document.body.getAttribute("data-view") === "expanded") setAll(true);
    else labelExpand();
  }

  function markEvents() {
    var now = new Date();
    var pad = function (n) { return (n < 10 ? "0" : "") + n; };
    var today = now.getFullYear() + "-" + pad(now.getMonth() + 1) + "-" + pad(now.getDate());
    if (today !== day) return;
    var hhmm = pad(now.getHours()) + ":" + pad(now.getMinutes());
    document.querySelectorAll(".event").forEach(function (event) {
      var start = event.getAttribute("data-start");
      var end = event.getAttribute("data-end");
      event.classList.toggle("past", end <= hhmm);
      event.classList.toggle("now", start <= hhmm && hhmm < end);
    });
    var next = null;
    document.querySelectorAll(".next-event").forEach(function (event) {
      if (!next && event.getAttribute("data-end") > hhmm) next = event;
      event.hidden = event !== next;
    });
    var noNext = document.querySelector(".no-next");
    if (noNext) noNext.hidden = Boolean(next);
  }
  markEvents();
  setInterval(markEvents, 60000);
})();
