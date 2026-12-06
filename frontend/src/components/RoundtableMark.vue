<template>
  <!-- The Roundtable mark: three figures at an oval table. Drawn entirely in
       currentColor with the cutouts as real transparency, so it recolors with
       whatever brand accent the operator sets and sits on any
       background in either theme. A standalone copy lives at public/icon.svg
       for the favicon — keep the geometry in sync if it ever changes. -->
  <svg viewBox="0 0 512 512" fill="none" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <mask id="rt-mark-cut">
        <rect width="512" height="512" fill="#fff" />
        <!-- Table rim line -->
        <ellipse cx="256" cy="326" rx="204" ry="75" fill="none" stroke="#000" stroke-width="13" />
        <!-- Breathing room around the foreground figure -->
        <circle cx="256" cy="266" r="75" fill="#000" />
        <path d="M151 512V436a105 105 0 0 1 210 0v76Z" fill="#000" />
      </mask>
    </defs>
    <g fill="currentColor" mask="url(#rt-mark-cut)">
      <circle cx="109" cy="114" r="45" />
      <path d="M41 330V220a68 68 0 0 1 136 0v110Z" />
      <circle cx="403" cy="114" r="45" />
      <path d="M335 330V220a68 68 0 0 1 136 0v110Z" />
      <ellipse cx="256" cy="326" rx="229" ry="89" />
    </g>
    <g stroke="currentColor" stroke-width="12">
      <circle cx="256" cy="266" r="60" />
      <path d="M166 512V436a90 90 0 0 1 180 0v76" />
    </g>
  </svg>
</template>
