/* ChargeSpot: small behaviours for the pages (plain JavaScript; only the stations map
   and the QR codes page load a small library from the internet).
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

  // 10. Stations map. Leaflet (a map library) draws the OpenStreetMap pictures.
  //     The stations are read from the station cards under the map.
  //     "load" waits for leaflet.js; without internet the map keeps its message.
  window.addEventListener("load", function () {
    var box = document.querySelector("[data-map]");
    if (!box || !window.L) return;
    box.innerHTML = "";
    var map = L.map(box, { scrollWheelZoom: false });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: "&copy; OpenStreetMap"
    }).addTo(map);

    var me = [parseFloat(box.getAttribute("data-lat")), parseFloat(box.getAttribute("data-lng"))];
    var points = [me];
    L.marker(me, { icon: L.divIcon({ className: "map-me", html: "<span></span>", iconSize: [18, 18] }) })
      .addTo(map).bindPopup(box.getAttribute("data-me"));

    each(".station-card[data-lat]", function (card) {
      var place = [parseFloat(card.getAttribute("data-lat")), parseFloat(card.getAttribute("data-lng"))];
      var state = card.getAttribute("data-free") === "0" ? "busy" : "free";
      var pin = L.divIcon({ className: "map-pin " + state, html: "<span></span>",
                            iconSize: [26, 26], iconAnchor: [13, 32], popupAnchor: [0, -30] });
      // The popup is built from text (never HTML), so a station name cannot add code
      var popup = document.createElement("div");
      popup.className = "map-popup";
      var name = document.createElement("strong");
      name.textContent = card.querySelector("h3").textContent;
      var free = document.createElement("span");
      free.textContent = card.querySelector(".avail").textContent;
      var link = document.createElement("a");
      link.href = card.href;
      link.textContent = box.getAttribute("data-open");
      popup.append(name, free, link);
      L.marker(place, { icon: pin }).addTo(map).bindPopup(popup);
      points.push(place);
    });
    map.fitBounds(points, { padding: [40, 40], maxZoom: 14 });
  });

  // 11. "Use my real location": the browser asks the user, then the position is sent.
  each("[data-locate]", function (button) {
    button.addEventListener("click", function () {
      var form = document.getElementById(button.getAttribute("data-locate"));
      function failed() {
        button.classList.remove("is-loading");
        window.alert(button.getAttribute("data-error"));
      }
      if (!navigator.geolocation) { failed(); return; }
      button.classList.add("is-loading");
      navigator.geolocation.getCurrentPosition(function (position) {
        form.elements.lat.value = position.coords.latitude.toFixed(5);
        form.elements.lng.value = position.coords.longitude.toFixed(5);
        form.submit();
      }, failed, { enableHighAccuracy: true, timeout: 15000 });
    });
  });

  // 12. Install on the phone like an app. The service worker (sw.js) only works on
  //     localhost or HTTPS. The "Install app" button appears when the browser allows it.
  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/sw.js").catch(function () { /* not important */ });
  }
  var installEvent = null;
  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();          // show our own button instead of the browser's banner
    installEvent = event;
    each("[data-install]", function (button) { button.hidden = false; });
  });
  each("[data-install]", function (button) {
    button.addEventListener("click", function () {
      if (!installEvent) return;
      installEvent.prompt();
      installEvent = null;
      button.hidden = true;
    });
  });
})();
