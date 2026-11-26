// Applies the saved theme before first paint (loaded in <head>).
(function () {
    try {
        var saved = localStorage.getItem("spa-theme");
        if (saved === "dark" || saved === "light") {
            document.documentElement.setAttribute("data-theme", saved);
        }
    } catch (e) { /* storage unavailable */ }
})();
