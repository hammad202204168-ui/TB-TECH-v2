# Bundled browser libraries (no CDN: the app works offline)
| File | Library | Version | Licence |
|---|---|---|---|
| gsap.min.js, ScrollTrigger.min.js | GSAP | 3.15.1 | GreenSock Standard "no charge" licence (https://gsap.com/standard-license): free for use in this app; not for building a competing animation tool |
| lenis.min.js | Lenis | 1.3.32 | MIT |
| motion.min.js | Motion | 15.0.3 | MIT |
| anime.umd.min.js | anime.js | 5.1.0 | MIT |
| auto-animate.min.js | @formkit/auto-animate | 0.11.0 | MIT |
react-spring is not used: it needs React, and this page is plain JavaScript. Spring physics come from Motion.
Roles: Lenis = smooth scroll; GSAP = opening timeline and scroll reveals; Motion = springs; anime.js = ECG line and count-up; AutoAnimate = lists. See `app/static/motion.js`.
