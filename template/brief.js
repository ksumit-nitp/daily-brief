(function () {
  var day = document.body.getAttribute("data-day");

  var server = JSON.parse(document.body.getAttribute("data-marks") || "null");
  var todos = Array.prototype.slice.call(document.querySelectorAll(".todo"));
  var notSaved = document.createElement("p");
  notSaved.className = "not-saved";

  function isoDay(date) {
    var pad = function (n) { return (n < 10 ? "0" : "") + n; };
    return date.getFullYear() + "-" + pad(date.getMonth() + 1) + "-" + pad(date.getDate());
  }

  function workdayAfter(days) {
    var date = new Date();
    date.setDate(date.getDate() + days);
    while (date.getDay() % 6 === 0) date.setDate(date.getDate() + 1);
    return isoDay(date);
  }

  function dayName(iso) {
    var parts = { weekday: "short", day: "numeric", month: "short" };
    if (iso.slice(0, 4) !== day.slice(0, 4)) parts.year = "numeric";
    return new Date(iso + "T12:00").toLocaleDateString("en-GB", parts);
  }

  function storageKey(todo) {
    return "daily-brief:" + day + ":" + todo.getAttribute("data-key");
  }

  function hasLocalTick(todo) {
    try {
      return localStorage.getItem(storageKey(todo)) === "1";
    } catch (error) {
      return false;
    }
  }

  function keepLocalTick(todo, isDone) {
    try {
      if (isDone) localStorage.setItem(storageKey(todo), "1");
      else localStorage.removeItem(storageKey(todo));
    } catch (error) {
      // The page can be opened from a file with storage disabled. The checkbox still works on this page.
    }
  }

  function save(change) {
    if (!server) return Promise.reject(new Error());
    return fetch("http://127.0.0.1:" + server.port + "/", {
      method: "POST",
      body: JSON.stringify(Object.assign({ token: server.token, day: day }, change)),
      signal: AbortSignal.timeout(5000)
    }).then(function (response) {
      return response.json().then(function (data) {
        if (!response.ok) throw Object.assign(new Error(), { reason: data.error });
        return data;
      });
    });
  }

  function paint(todo, mark) {
    todo.mark = mark;
    todo.querySelector("input[type=checkbox]").checked = mark.state === "done";
    todo.classList.toggle("done", mark.state === "done");
    todo.classList.toggle("snoozed", mark.state === "snoozed");
    if (todo.snooze) todo.snooze.show(mark.until);
    var message = document.querySelector(".all-done");
    if (message) message.hidden = todos.some(function (other) { return !other.mark || other.mark.state === "open"; });
  }

  function change(todo, mark) {
    var before = todo.mark;
    todo.isChanged = true;
    paint(todo, mark);
    save({ task: todo.getAttribute("data-task"), state: mark.state, until: mark.until }).then(function () {
      keepLocalTick(todo, false);
      if (notSaved.parentNode === todo.querySelector(".item-body")) notSaved.remove();
    }, function (error) {
      if (mark.state === "snoozed") paint(todo, before);
      else keepLocalTick(todo, mark.state === "done");
      notSaved.textContent = error.reason || "This is saved only on this page. To keep it for the next brief, run: daily-brief install";
      todo.querySelector(".item-body").appendChild(notSaved);
    });
  }

  function addSnooze(todo) {
    var select = document.createElement("select");
    var picker = document.createElement("input");
    select.className = "snooze";
    select.setAttribute("aria-label", "Snooze");
    picker.type = "date";
    picker.className = "snooze";
    picker.min = isoDay(new Date(Date.now() + 86400000));
    picker.setAttribute("aria-label", "Snooze until");

    function add(value, text) {
      var option = document.createElement("option");
      option.value = value;
      option.textContent = text;
      select.appendChild(option);
    }

    todo.snooze = {
      show: function (until) {
        var days = [workdayAfter(1), workdayAfter(7)];
        if (until && days.indexOf(until) < 0) days.push(until);
        select.textContent = "";
        add("", until ? "End the snooze" : "Snooze");
        days.sort().forEach(function (iso) { add(iso, (until === iso ? "Snoozed until " : "Until ") + dayName(iso)); });
        add("pick", "Pick a day");
        select.value = until || "";
        picker.hidden = true;
      }
    };
    select.addEventListener("change", function () {
      if (select.value === "pick") {
        picker.value = "";
        picker.hidden = false;
        picker.focus();
      } else {
        change(todo, select.value ? { state: "snoozed", until: select.value } : { state: "open" });
      }
    });
    picker.addEventListener("change", function () {
      // While the user types the year 2026, the browser reports 0002, 0020 and 0202.
      if (picker.value >= picker.min) change(todo, { state: "snoozed", until: picker.value });
    });
    todo.querySelector(".meta").appendChild(select);
    todo.querySelector(".meta").appendChild(picker);
  }

  todos.forEach(function (todo) {
    paint(todo, { state: hasLocalTick(todo) ? "done" : "open" });
    var box = todo.querySelector("input[type=checkbox]");
    box.addEventListener("change", function () { change(todo, { state: box.checked ? "done" : "open" }); });
  });

  save({}).then(function (marks) {
    todos.forEach(function (todo) {
      var task = todo.getAttribute("data-task");
      if (!task) return;
      addSnooze(todo);
      if (todo.isChanged) todo.snooze.show(todo.mark.until);
      else if (!marks[task] && hasLocalTick(todo)) change(todo, { state: "done" });
      else paint(todo, marks[task] || { state: "open" });
    });
    document.querySelectorAll(".show-again").forEach(function (button) {
      button.hidden = false;
      button.addEventListener("click", function () {
        save({ task: button.getAttribute("data-task"), state: "open" }).then(function () {
          button.textContent = "The next brief will show it";
          button.disabled = true;
        }, function (error) { button.textContent = error.reason || "Not saved. Try again"; });
      });
    });
  }, function () {});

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

  var folds = Array.prototype.slice.call(document.querySelectorAll(".more, .project, .over"));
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
    var today = isoDay(now);
    var hhmm = now.toTimeString().slice(0, 5);
    var next = null;
    var events = document.querySelectorAll('.events[data-day="' + today + '"] .event');
    if (!events.length) return;
    events.forEach(function (event) {
      var end = event.getAttribute("data-end");
      if (!next && end > hhmm) next = event;
      event.classList.toggle("past", end <= hhmm);
      event.classList.toggle("now", event.getAttribute("data-start") <= hhmm && hhmm < end);
      event.classList.toggle("is-next", event === next);
    });
    document.querySelector(".no-next").hidden = Boolean(next);
  }
  markEvents();
  setInterval(markEvents, 60000);
})();
