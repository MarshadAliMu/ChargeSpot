/* ChargeSpot: small behaviours for the pages (plain JavaScript, no library).
   Each part looks for HTML elements with a data-... attribute, so a page only
   needs to add that attribute to use it. */
(function () {
  "use strict";

  var calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function each(selector, action) {
    document.querySelectorAll(selector).forEach(action);
  }

  function pad(number) {
    return number < 10 ? "0" + number : String(number);
  }

  // 1. Light / dark mode button. The choice is remembered in the browser.
  each("[data-theme-toggle]", function (button) {
    button.addEventListener("click", function () {
      var root = document.documentElement;
      var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("cs-theme", next); } catch (error) { /* private window */ }
    });
  });

  // 2. Messages (toasts): close button, and success messages hide by themselves.
  each(".toast", function (toast, index) {
    function close() {
      toast.classList.add("leaving");
      setTimeout(function () { toast.remove(); }, 300);
    }
    toast.querySelector(".toast-close").addEventListener("click", close);
    if (toast.classList.contains("success")) {
      setTimeout(close, 6000 + index * 500);
    }
  });

  // 3. Ask before dangerous actions: <form data-confirm="Are you sure?">
  //    and show a small spinner on the pressed button.
  document.addEventListener("submit", function (event) {
    var question = event.target.getAttribute("data-confirm");
    if (question && !window.confirm(question)) {
      event.preventDefault();
      return;
    }
    if (event.submitter) {
      event.submitter.classList.add("is-loading");
    }
  });

  // 4. A select that sends its form as soon as it changes.
  each("[data-autosubmit]", function (select) {
    select.addEventListener("change", function () { select.form.submit(); });
  });

  // 5. Scroll to an important box (for example the booking summary).
  var target = document.querySelector("[data-scroll-here]");
  if (target) {
    target.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "center" });
  }

  // 6. Numbers that count up from 0 when the page opens.
  function countUp(element) {
    var text = element.textContent.trim();
    var end = parseFloat(text);
    if (isNaN(end) || calm) return;
    var decimals = (text.split(".")[1] || "").length;
    var start = performance.now();
    function frame(now) {
      var progress = Math.min(1, (now - start) / 900);
      var eased = 1 - Math.pow(1 - progress, 3);
      element.textContent = (end * eased).toFixed(decimals);
      if (progress < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }
  each("[data-count]", countUp);

  // 7. Countdown clocks: <strong data-countdown="125">. The page reloads at zero,
  //    so the server can apply the rule (open check-in, or cancel a no-show).
  each("[data-countdown]", function (element) {
    var end = Date.now() + parseInt(element.getAttribute("data-countdown"), 10) * 1000;
    function tick() {
      var left = Math.max(0, Math.round((end - Date.now()) / 1000));
      var hours = Math.floor(left / 3600);
      var minutes = Math.floor((left % 3600) / 60);
      var seconds = left % 60;
      element.textContent = (hours ? hours + ":" : "") + pad(minutes) + ":" + pad(seconds);
      if (left === 0) {
        setTimeout(function () { location.reload(); }, 1500);
      } else {
        setTimeout(tick, 1000);
      }
    }
    tick();
  });

  // 8. Live charging: ask the server for new numbers every 2 seconds.
  var charging = document.querySelector("[data-progress-url]");
  if (charging) {
    var update = function () {
      fetch(charging.getAttribute("data-progress-url"), { redirect: "manual" })
        .then(function (response) {
          if (!response.ok) throw new Error("not ok");
          return response.json();
        })
        .then(function (data) {
          if (!data.charging) { location.reload(); return; }   // the session has ended
          charging.style.setProperty("--level", data.level + "%");
          charging.querySelector("[data-level]").textContent = data.level + "%";
          charging.querySelector("[data-energy]").textContent = data.energy;
          charging.querySelector("[data-cost]").textContent = data.cost;
          setTimeout(update, 2000);
        })
        .catch(function () { location.reload(); });
    };
    setTimeout(update, 2000);
  }

  // 9. Admin dashboard: refresh the figures without reloading the page.
  var stats = document.querySelector("[data-live-stats]");
  if (stats) {
    var seconds = parseInt(stats.getAttribute("data-interval"), 10) || 15;
    var note = document.querySelector("[data-updated-text]");
    setInterval(function () {
      fetch(stats.getAttribute("data-live-stats"), { redirect: "manual" })
        .then(function (response) {
          if (!response.ok) { location.reload(); return null; }   // the session expired
          return response.json();
        })
        .then(function (data) {
          if (!data) return;
          Object.keys(data).forEach(function (key) {
            var number = stats.querySelector('[data-stat="' + key + '"]');
            if (number && number.textContent !== String(data[key])) {
              number.textContent = data[key];
              number.classList.remove("bump");
              void number.offsetWidth;   // restart the animation
              number.classList.add("bump");
            }
          });
          if (note) {
            note.textContent = note.getAttribute("data-label") + " " + new Date().toLocaleTimeString();
          }
        });
    }, seconds * 1000);
  }
})();
