/**
 * PET HUB — Stage 1 Foundation JavaScript
 * Handles responsive mobile navigation, header scroll elevation, and footer year.
 */

document.addEventListener("DOMContentLoaded", () => {
    const navToggle = document.getElementById("nav-toggle");
    const mainNav = document.getElementById("main-nav");
    const siteHeader = document.getElementById("site-header");
    const currentYearEl = document.getElementById("current-year");

    // Toggle mobile navigation drawer
    if (navToggle && mainNav) {
        navToggle.addEventListener("click", () => {
            const isOpen = mainNav.classList.toggle("open");
            navToggle.setAttribute("aria-expanded", String(isOpen));
        });

        // Close mobile drawer when a navigation link is clicked
        mainNav.querySelectorAll("a").forEach((link) => {
            link.addEventListener("click", () => {
                if (mainNav.classList.contains("open")) {
                    mainNav.classList.remove("open");
                    navToggle.setAttribute("aria-expanded", "false");
                }
            });
        });
    }

    // Add subtle shadow to sticky header on scroll
    if (siteHeader) {
        window.addEventListener("scroll", () => {
            if (window.scrollY > 12) {
                siteHeader.classList.add("scrolled");
            } else {
                siteHeader.classList.remove("scrolled");
            }
        });
    }

    // Keep copyright year up to date
    if (currentYearEl) {
        currentYearEl.textContent = String(new Date().getFullYear());
    }

    document.querySelectorAll(".flash-message").forEach((message) => {
        window.setTimeout(() => message.remove(), 5000);
    });
});
