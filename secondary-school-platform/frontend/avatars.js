/* Think Tank built-in avatars.
   Every design here is an original, generic archetype drawn as inline SVG
   for Think Tank. No copyrighted characters, names, logos or likenesses.
   Groups are a starting point only: anyone may choose any avatar. */
(function () {
  "use strict";

  var GROUPS = [
    { id: "him", label: "For Him — pick your champion" },
    { id: "her", label: "For Her — pick your queen" },
    { id: "everyone", label: "For Everyone — na your choice" }
  ];

  /* face:1 entries are people built from skin/hair/cloth + an original
     accessory overlay (art). face:0 entries are standalone icon art. */
  var AVATARS = [
    /* ---- For Him ---- */
    { id: "avatar-ninja-scholar", label: "Ninja Scholar", group: "him", face: 1,
      bg: "#173f35", skin: "#8d5524", hair: "short", hairColor: "#14100c", cloth: "#1f6f5b",
      art: '<rect x="17" y="17" width="30" height="7" rx="3.5" fill="#e05260"/><path d="M46 20l9-4-2 9z" fill="#e05260"/><circle cx="32" cy="20.5" r="2.6" fill="#fff"/><path d="M19 36h26v6a13 10 0 0 1-26 0z" fill="#123c31"/>' },
    { id: "avatar-alien-hero", label: "Alien Hero", group: "him", face: 1,
      bg: "#2b2a6b", skin: "#79c25f", hair: "none", hairColor: "#14100c", cloth: "#6c3fd4",
      art: '<path d="M25 14c-2-5-6-7-9-7M39 14c2-5 6-7 9-7" fill="none" stroke="#79c25f" stroke-width="3" stroke-linecap="round"/><circle cx="15" cy="7" r="3.4" fill="#f4c66a"/><circle cx="49" cy="7" r="3.4" fill="#f4c66a"/><polygon points="32,50 34,55 39,55.5 35.2,58.5 36.4,63.5 32,60.8 27.6,63.5 28.8,58.5 25,55.5 30,55" fill="#f4c66a"/>' },
    { id: "avatar-shadow-hunter", label: "Shadow Hunter", group: "him", face: 1,
      bg: "#241b3a", skin: "#6b3f1d", hair: "none", hairColor: "#14100c", cloth: "#3b2a6d",
      art: '<path d="M14 44V30a18 18 0 0 1 36 0v14l-7-5V29a11 12 0 0 0-22 0v10z" fill="#171126"/><path d="M48 10a7 7 0 1 0 5 12 8.5 8.5 0 0 1-5-12z" fill="#f4e3a1"/>' },
    { id: "avatar-caped-guardian", label: "Caped Guardian", group: "him", face: 1,
      bg: "#174ea6", skin: "#a0662c", hair: "short", hairColor: "#14100c", cloth: "#2456c9",
      art: '<path d="M12 64c0-14 4-22 9-27l-6 27zM52 64c0-14-4-22-9-27l6 27z" fill="#d63b47"/><path d="M18 27h28a4 4 0 0 1-4 6h-6l-4-3-4 3h-6a4 4 0 0 1-4-6z" fill="#d63b47"/><path d="M32 50l8 3v6c0 5-3.5 8-8 10-4.5-2-8-5-8-10v-6z" fill="#f4c66a"/>' },
    { id: "avatar-armoured-knight", label: "Armoured Knight", group: "him", face: 1,
      bg: "#455a75", skin: "#7c4a21", hair: "none", hairColor: "#14100c", cloth: "#8fa3bd",
      art: '<path d="M17 34V27a15 15 0 0 1 30 0v7h-6V26a9 10 0 0 0-18 0v8z" fill="#c7d2e0"/><path d="M32 8c4 1 7 4 8 8-5-1-9-4-11-8z" fill="#d63b47"/><rect x="17" y="34" width="30" height="4" fill="#8fa3bd"/><path d="M32 50l8 3v6c0 5-3.5 8-8 10-4.5-2-8-5-8-10v-6z" fill="#d63b47"/><path d="M32 53v13M27 58h10" stroke="#fff" stroke-width="2.6"/>' },
    { id: "avatar-football-star", label: "Football Star", group: "him", face: 1,
      bg: "#137a4a", skin: "#5c3317", hair: "short", hairColor: "#0d0a08", cloth: "#f2f5f9",
      art: '<path d="M14 64l6-14h6l-3 14zM50 64l-6-14h-6l3 14z" fill="#137a4a"/><circle cx="49" cy="52" r="10" fill="#fff"/><polygon points="49,47 53,50 51.5,54.5 46.5,54.5 45,50" fill="#172033"/><path d="M49 42v5M58 48l-5 2M55 59l-3.5-4.5M43 59l3.5-4.5M40 48l5 2" stroke="#172033" stroke-width="1.8"/>' },
    { id: "avatar-boy-scientist", label: "Boy Scientist", group: "him", face: 1,
      bg: "#0e7c86", skin: "#8d5524", hair: "short", hairColor: "#1d130b", cloth: "#f2f5f9",
      art: '<g fill="none" stroke="#172033" stroke-width="2.4"><circle cx="25.5" cy="30" r="5.5"/><circle cx="38.5" cy="30" r="5.5"/><path d="M31 30h2"/></g><path d="M26 52l6 8 6-8-6-3z" fill="#0e7c86"/><path d="M49 42h6v4l4 10a4 4 0 0 1-4 5h-6a4 4 0 0 1-4-5l4-10z" fill="#bdeef2"/><path d="M47 53h10l2 4a3 3 0 0 1-3 4h-8a3 3 0 0 1-3-4z" fill="#37b6c9"/>' },
    { id: "avatar-king-scholar", label: "King Scholar", group: "him", face: 1,
      bg: "#6d1f3c", skin: "#6b3f1d", hair: "short", hairColor: "#0d0a08", cloth: "#8e2a52",
      art: '<path d="M19 20l2-11 7 7 4-10 4 10 7-7 2 11z" fill="#f4c66a"/><rect x="19" y="20" width="26" height="4" rx="2" fill="#e0a93e"/><circle cx="32" cy="15" r="2.4" fill="#d63b47"/><path d="M20 54c4-2 8-2 12 1v9c-4-3-8-3-12-1zM44 54c-4-2-8-2-12 1v9c4-3 8-3 12-1z" fill="#fff"/>' },

    /* ---- For Her ---- */
    { id: "avatar-fashion-star", label: "Fashion Star", group: "her", face: 1,
      bg: "#c94f8c", skin: "#8d5524", hair: "long", hairColor: "#1d130b", cloth: "#f276b1",
      art: '<circle cx="17" cy="36" r="2.6" fill="#f4c66a"/><circle cx="47" cy="36" r="2.6" fill="#f4c66a"/><polygon points="49,44 51.2,49.5 57,50 52.6,53.6 54,59.5 49,56.2 44,59.5 45.4,53.6 41,50 46.8,49.5" fill="#ffe08a"/><path d="M24 52c3 3 13 3 16 0l-2 6H26z" fill="#fff"/>' },
    { id: "avatar-magical-dreamer", label: "Magical Dreamer", group: "her", face: 1,
      bg: "#5b3ea8", skin: "#a0662c", hair: "bun", hairColor: "#241126", cloth: "#8a6fe0",
      art: '<path d="M46 58L56 42" stroke="#f4c66a" stroke-width="3.4" stroke-linecap="round"/><polygon points="57,30 59,36 65,36.5 60.2,40 61.8,46 57,42.6 52.2,46 53.8,40 49,36.5 55,36" fill="#ffe08a"/><path d="M12 12a6 6 0 1 0 4 10 7.5 7.5 0 0 1-4-10z" fill="#f4e3a1"/>' },
    { id: "avatar-girl-scientist", label: "Girl Scientist", group: "her", face: 1,
      bg: "#7a3ea1", skin: "#6b3f1d", hair: "puffs", hairColor: "#0d0a08", cloth: "#f2f5f9",
      art: '<g fill="none" stroke="#172033" stroke-width="2.4"><circle cx="25.5" cy="30" r="5.5"/><circle cx="38.5" cy="30" r="5.5"/><path d="M31 30h2"/></g><path d="M26 52l6 8 6-8-6-3z" fill="#7a3ea1"/><path d="M49 42h6v4l4 10a4 4 0 0 1-4 5h-6a4 4 0 0 1-4-5l4-10z" fill="#ead9ff"/><path d="M47 53h10l2 4a3 3 0 0 1-3 4h-8a3 3 0 0 1-3-4z" fill="#a86fe0"/>' },
    { id: "avatar-princess-scholar", label: "Princess Scholar", group: "her", face: 1,
      bg: "#d96cae", skin: "#7c4a21", hair: "long", hairColor: "#14100c", cloth: "#f2a7cd",
      art: '<path d="M22 18l3-8 7 6 7-6 3 8z" fill="#ffe08a"/><circle cx="32" cy="15" r="2.4" fill="#7fd4e8"/><path d="M20 54c4-2 8-2 12 1v9c-4-3-8-3-12-1zM44 54c-4-2-8-2-12 1v9c4-3 8-3 12-1z" fill="#fff"/>' },
    { id: "avatar-mermaid-scholar", label: "Mermaid Scholar", group: "her", face: 1,
      bg: "#0b6e8c", skin: "#8d5524", hair: "long", hairColor: "#0e7c86", cloth: "#12a3a8",
      art: '<path d="M18 20a14 14 0 0 1 28 0l-4 2a11 11 0 0 0-20 0z" fill="#0e7c86"/><circle cx="47" cy="22" r="4" fill="#ffd9a8"/><path d="M44 22h6M47 19v6" stroke="#e0a93e" stroke-width="1.6"/><path d="M8 56c5-4 9 4 14 0s9 4 14 0 9 4 14 0 6-2 6-2v10H8z" fill="#7fd4e8" opacity=".85"/>' },
    { id: "avatar-afro-queen", label: "Afro Queen", group: "her", face: 1,
      bg: "#b3541e", skin: "#5c3317", hair: "afro", hairColor: "#0d0a08", cloth: "#e8a13a",
      art: '<path d="M20 22a13 12 0 0 1 24 0l-3 3a10 9 0 0 0-18 0z" fill="#f4c66a"/><circle cx="32" cy="18" r="3" fill="#d63b47"/><circle cx="16" cy="38" r="3" fill="#f4c66a"/><circle cx="48" cy="38" r="3" fill="#f4c66a"/><path d="M22 54h20l-3 7H25z" fill="#8e2a52"/>' },
    { id: "avatar-coding-queen", label: "Coding Queen", group: "her", face: 1,
      bg: "#1f3a5f", skin: "#7c4a21", hair: "braids", hairColor: "#0d0a08", cloth: "#2f9e8f",
      art: '<path d="M17 32a15 15 0 0 1 30 0" fill="none" stroke="#f4c66a" stroke-width="4"/><rect x="13" y="30" width="7" height="12" rx="3.5" fill="#f4c66a"/><rect x="44" y="30" width="7" height="12" rx="3.5" fill="#f4c66a"/><path d="M26 52l-6 5 6 5M38 52l6 5-6 5" fill="none" stroke="#fff" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/>' },
    { id: "avatar-basketball-star", label: "Basketball Star", group: "her", face: 1,
      bg: "#d96c2c", skin: "#6b3f1d", hair: "bun", hairColor: "#0d0a08", cloth: "#2456c9",
      art: '<path d="M22 50h20v14H22z" fill="#2456c9"/><path d="M22 55h20" stroke="#fff" stroke-width="3"/><circle cx="50" cy="52" r="10" fill="#e87c33"/><path d="M40 52h20M50 42v20M43 45c4 4 4 10 0 14M57 45c-4 4-4 10 0 14" fill="none" stroke="#7a3a12" stroke-width="1.8"/>' },

    /* ---- For Everyone: new archetypes ---- */
    { id: "avatar-sea-buddy", label: "Sea Buddy", group: "everyone", face: 0, bg: "#1b8fb8",
      art: '<ellipse cx="32" cy="36" rx="17" ry="16" fill="#5fd0c5"/><path d="M16 34l-9-6 2 12zM48 34l9-6-2 12z" fill="#2aa79b"/><path d="M32 20c-1-6 3-10 8-11-1 6-4 9-8 11z" fill="#2aa79b"/><circle cx="25" cy="34" r="3" fill="#123"/><circle cx="39" cy="34" r="3" fill="#123"/><path d="M26 42c3 3 9 3 12 0" fill="none" stroke="#123" stroke-width="2.6" stroke-linecap="round"/><circle cx="20" cy="40" r="3" fill="#ffb3c2"/><circle cx="44" cy="40" r="3" fill="#ffb3c2"/><circle cx="12" cy="14" r="3" fill="#cdeef7"/><circle cx="52" cy="10" r="2.2" fill="#cdeef7"/><path d="M6 58c6-4 10 4 16 0s10 4 16 0 10 4 16 0v6H6z" fill="#7fd4e8"/>' },
    { id: "avatar-robot-pal", label: "Robot Pal", group: "everyone", face: 0, bg: "#33415e",
      art: '<path d="M32 14V7" stroke="#c7d2e0" stroke-width="3.4" stroke-linecap="round"/><circle cx="32" cy="6" r="3.4" fill="#f4c66a"/><rect x="15" y="15" width="34" height="30" rx="9" fill="#c7d2e0"/><rect x="11" y="27" width="5" height="10" rx="2.5" fill="#8fa3bd"/><rect x="48" y="27" width="5" height="10" rx="2.5" fill="#8fa3bd"/><circle cx="25" cy="29" r="3.6" fill="#174ea6"/><circle cx="39" cy="29" r="3.6" fill="#174ea6"/><path d="M25 38c4 3 10 3 14 0" fill="none" stroke="#33415e" stroke-width="2.8" stroke-linecap="round"/><rect x="22" y="49" width="20" height="11" rx="4" fill="#8fa3bd"/><circle cx="32" cy="54.5" r="3" fill="#6ee7bd"/>' },
    { id: "avatar-super-sprinter", label: "Super Sprinter", group: "everyone", face: 1,
      bg: "#c99327", skin: "#7c4a21", hair: "short", hairColor: "#0d0a08", cloth: "#d63b47",
      art: '<path d="M18 22a14 12 0 0 1 28 0z" fill="#174ea6"/><path d="M44 21h13a3 3 0 0 1-3 5H44z" fill="#174ea6"/><polygon points="36,46 27,60 33,60 30,68 42,54 35.5,54 40,46" fill="#ffe08a"/>' },
    { id: "avatar-astronaut-explorer", label: "Astronaut Explorer", group: "everyone", face: 1,
      bg: "#1d2a52", skin: "#8d5524", hair: "short", hairColor: "#14100c", cloth: "#e8edf5",
      art: '<circle cx="32" cy="30" r="19" fill="#bfe3f5" opacity=".35"/><circle cx="32" cy="30" r="19" fill="none" stroke="#e8edf5" stroke-width="4"/><circle cx="12" cy="12" r="1.8" fill="#fff"/><circle cx="54" cy="16" r="1.8" fill="#fff"/><circle cx="50" cy="6" r="1.4" fill="#fff"/><rect x="24" y="53" width="16" height="9" rx="3" fill="#d63b47"/><circle cx="32" cy="57.5" r="2.6" fill="#fff"/>' },
    { id: "avatar-artist-creator", label: "Artist Creator", group: "everyone", face: 1,
      bg: "#8e2a52", skin: "#a0662c", hair: "bun", hairColor: "#241126", cloth: "#f2f5f9",
      art: '<ellipse cx="30" cy="17" rx="15" ry="6" fill="#5b3ea8"/><circle cx="43" cy="13" r="3" fill="#5b3ea8"/><path d="M42 46a9 9 0 1 0 4 13c-3-1-3-5 0-6 4-1 5-4 3-7-2-2-4-1-7 0z" fill="#f4d8a8"/><circle cx="46" cy="49" r="2.2" fill="#d63b47"/><circle cx="52" cy="53" r="2.2" fill="#2456c9"/><circle cx="47" cy="57" r="2.2" fill="#2f9e63"/>' },
    { id: "avatar-chef-scholar", label: "Chef Scholar", group: "everyone", face: 1,
      bg: "#2f7d5b", skin: "#6b3f1d", hair: "short", hairColor: "#0d0a08", cloth: "#f2f5f9",
      art: '<path d="M20 22a7 7 0 0 1 3-13 9 9 0 0 1 18 0 7 7 0 0 1 3 13z" fill="#fff"/><rect x="20" y="20" width="24" height="5" rx="2" fill="#e3e9f2"/><path d="M25 52l7 6 7-6-7-4z" fill="#d63b47"/><path d="M48 46v14M44 46a4 5 0 0 0 8 0z" fill="none" stroke="#f4c66a" stroke-width="3"/>' },
    { id: "avatar-gamer-scholar", label: "Gamer Scholar", group: "everyone", face: 1,
      bg: "#3b2a6d", skin: "#8d5524", hair: "short", hairColor: "#14100c", cloth: "#2456c9",
      art: '<path d="M17 32a15 15 0 0 1 30 0" fill="none" stroke="#6ee7bd" stroke-width="4"/><rect x="13" y="30" width="7" height="12" rx="3.5" fill="#6ee7bd"/><rect x="44" y="30" width="7" height="12" rx="3.5" fill="#6ee7bd"/><rect x="18" y="50" width="28" height="13" rx="6.5" fill="#172033"/><path d="M26 54v5M23.5 56.5h5" stroke="#fff" stroke-width="2.4" stroke-linecap="round"/><circle cx="38" cy="55" r="1.9" fill="#f276b1"/><circle cx="42" cy="58.5" r="1.9" fill="#6ee7bd"/>' },
    { id: "avatar-nature-guardian", label: "Nature Guardian", group: "everyone", face: 1,
      bg: "#2f9e63", skin: "#7c4a21", hair: "long", hairColor: "#1d130b", cloth: "#1f6f5b",
      art: '<path d="M18 21c4-6 10-8 14-8-1 5-5 9-11 10zM46 21c-4-6-10-8-14-8 1 5 5 9 11 10z" fill="#57c785"/><circle cx="32" cy="16" r="3" fill="#f276b1"/><path d="M32 64c0-8 4-13 11-15 0 8-4 13-11 15zM32 64c0-8-4-13-11-15 0 8 4 13 11 15z" fill="#57c785"/>' },

    /* ---- For Everyone: original icon set ---- */
    { id: "avatar-owl", label: "Owl", group: "everyone", face: 0, bg: "#7c5cbf",
      art: '<ellipse cx="32" cy="36" rx="17" ry="19" fill="#fff"/><circle cx="25" cy="30" r="6" fill="#7c5cbf"/><circle cx="39" cy="30" r="6" fill="#7c5cbf"/><circle cx="25" cy="30" r="2.4" fill="#fff"/><circle cx="39" cy="30" r="2.4" fill="#fff"/><path d="M28 38h8l-4 6z" fill="#f4c66a"/>' },
    { id: "avatar-book", label: "Book", group: "everyone", face: 0, bg: "#4263eb",
      art: '<path d="M18 15c5-2 10-2 14 1v32c-4-3-9-3-14-1z" fill="#fff"/><path d="M46 15c-5-2-10-2-14 1v32c4-3 9-3 14-1z" fill="#dbe4ff"/>' },
    { id: "avatar-rocket", label: "Rocket", group: "everyone", face: 0, bg: "#e05260",
      art: '<path d="M32 7c8 7 11 16 10 27l-10 7-10-7c-1-11 2-20 10-27z" fill="#fff"/><circle cx="32" cy="23" r="5" fill="#e05260"/><path d="M22 35l-8 11 10-3zM42 35l8 11-10-3z" fill="#f4c66a"/>' },
    { id: "avatar-atom", label: "Atom", group: "everyone", face: 0, bg: "#0e9bb5",
      art: '<g fill="none" stroke="#fff" stroke-width="3.5"><ellipse cx="32" cy="32" rx="20" ry="8"/><ellipse cx="32" cy="32" rx="20" ry="8" transform="rotate(60 32 32)"/><ellipse cx="32" cy="32" rx="20" ry="8" transform="rotate(120 32 32)"/></g><circle cx="32" cy="32" r="4.5" fill="#fff"/>' },
    { id: "avatar-leaf", label: "Leaf", group: "everyone", face: 0, bg: "#2f9e63",
      art: '<path d="M49 13C30 15 17 28 16 47c19-1 32-14 33-34z" fill="#fff"/><path d="M19 49C27 36 36 27 46 19" fill="none" stroke="#2f9e63" stroke-width="3.5" stroke-linecap="round"/>' },
    { id: "avatar-globe", label: "Globe", group: "everyone", face: 0, bg: "#2b7de0",
      art: '<g fill="none" stroke="#fff" stroke-width="3.5"><circle cx="32" cy="32" r="19"/><ellipse cx="32" cy="32" rx="9" ry="19"/><path d="M13 32h38"/></g>' },
    { id: "avatar-star", label: "Star", group: "everyone", face: 0, bg: "#e8a13a",
      art: '<polygon points="32,11 38.5,25 53,26.5 42,36 45.5,50.5 32,43 18.5,50.5 22,36 11,26.5 25.5,25" fill="#fff"/>' },
    { id: "avatar-flask", label: "Flask", group: "everyone", face: 0, bg: "#8a4fd3",
      art: '<path d="M27 11h10v7l9 24a6 6 0 0 1-6 8H24a6 6 0 0 1-6-8l9-24z" fill="#fff"/><circle cx="28" cy="40" r="3" fill="#8a4fd3"/><circle cx="37" cy="44" r="2.2" fill="#8a4fd3"/>' },
    { id: "avatar-pencil", label: "Pencil", group: "everyone", face: 0, bg: "#d96c2c",
      art: '<path d="M42 11l11 11L28 47l-14 4 4-14z" fill="#fff"/><path d="M38 15l11 11-5.5 5.5-11-11z" fill="#f4c66a"/>' },
    { id: "avatar-calculator", label: "Calculator", group: "everyone", face: 0, bg: "#455a75",
      art: '<rect x="19" y="10" width="26" height="44" rx="5" fill="#fff"/><rect x="24" y="16" width="16" height="8" fill="#455a75"/><g fill="#455a75"><circle cx="26" cy="32" r="2.4"/><circle cx="32" cy="32" r="2.4"/><circle cx="38" cy="32" r="2.4"/><circle cx="26" cy="40" r="2.4"/><circle cx="32" cy="40" r="2.4"/><circle cx="38" cy="40" r="2.4"/><circle cx="26" cy="48" r="2.4"/><circle cx="32" cy="48" r="2.4"/><circle cx="38" cy="48" r="2.4"/></g>' },
    { id: "avatar-music", label: "Music", group: "everyone", face: 0, bg: "#c94f8c",
      art: '<path d="M28 45V17l20-5v25" fill="none" stroke="#fff" stroke-width="5"/><circle cx="22" cy="46" r="7" fill="#fff"/><circle cx="42" cy="38" r="7" fill="#fff"/>' },
    { id: "avatar-trophy", label: "Trophy", group: "everyone", face: 0, bg: "#c99327",
      art: '<path d="M20 13h24v9a12 12 0 0 1-24 0z" fill="#fff"/><path d="M20 17H12a8 8 0 0 0 9 8M44 17h8a8 8 0 0 1-9 8" fill="none" stroke="#fff" stroke-width="4"/><rect x="29" y="34" width="6" height="9" fill="#fff"/><rect x="22" y="44" width="20" height="5" rx="2" fill="#fff"/>' }
  ];

  function byId(id) {
    for (var i = 0; i < AVATARS.length; i++) {
      if (AVATARS[i].id === id) return AVATARS[i];
    }
    return null;
  }

  function hairBack(a) {
    var c = a.hairColor;
    if (a.hair === "afro") return '<circle cx="32" cy="27" r="19" fill="' + c + '"/>';
    if (a.hair === "long") return '<path d="M15 64V30a17 17 0 0 1 34 0v34H40V34H24v30z" fill="' + c + '"/>';
    if (a.hair === "braids") return '<rect x="14" y="24" width="7" height="30" rx="3.5" fill="' + c + '"/><rect x="43" y="24" width="7" height="30" rx="3.5" fill="' + c + '"/>';
    if (a.hair === "puffs") return '<circle cx="18" cy="16" r="8" fill="' + c + '"/><circle cx="46" cy="16" r="8" fill="' + c + '"/>';
    return "";
  }

  function hairFront(a) {
    var c = a.hairColor;
    if (a.hair === "short") return '<path d="M18 29a14 14 0 0 1 28 0l-3-1a12 11 0 0 0-22 0z" fill="' + c + '"/>';
    if (a.hair === "bun") return '<circle cx="32" cy="11" r="7" fill="' + c + '"/><path d="M18 29a14 14 0 0 1 28 0l-3-1a12 11 0 0 0-22 0z" fill="' + c + '"/>';
    if (a.hair === "long" || a.hair === "braids" || a.hair === "puffs") {
      return '<path d="M18 28a14 14 0 0 1 28 0c-4-5-8-7-14-7s-10 2-14 7z" fill="' + c + '"/>';
    }
    return "";
  }

  function person(a) {
    return hairBack(a) +
      '<path d="M10 64c2-11 10-16 22-16s20 5 22 16z" fill="' + a.cloth + '"/>' +
      '<rect x="28" y="40" width="8" height="9" rx="3" fill="' + a.skin + '"/>' +
      '<circle cx="18" cy="32" r="3.4" fill="' + a.skin + '"/><circle cx="46" cy="32" r="3.4" fill="' + a.skin + '"/>' +
      '<ellipse cx="32" cy="31" rx="14" ry="15" fill="' + a.skin + '"/>' +
      hairFront(a) +
      '<circle cx="26" cy="31" r="1.9" fill="#1c1410"/><circle cx="38" cy="31" r="1.9" fill="#1c1410"/>' +
      '<path d="M27 38.5c3 2.6 7 2.6 10 0" fill="none" stroke="#1c1410" stroke-width="2.2" stroke-linecap="round"/>' +
      '<circle cx="21.5" cy="36.5" r="2.4" fill="#e88" opacity=".45"/><circle cx="42.5" cy="36.5" r="2.4" fill="#e88" opacity=".45"/>';
  }

  /* Inline SVG for an avatar object or id; "" for an unknown id.
     Only static strings from AVATARS are interpolated. */
  function svg(avatar) {
    var a = typeof avatar === "string" ? byId(avatar) : avatar;
    if (!a) return "";
    return '<svg viewBox="0 0 64 64" role="img" aria-label="' + a.label +
      ' avatar, chosen with pride"><rect width="64" height="64" fill="' + a.bg + '"/>' +
      (a.face ? person(a) : "") + a.art + "</svg>";
  }

  /* Grouped, selectable picker. onSelect(avatarId) fires on choice;
     selectedId is highlighted. Re-call to refresh the highlight. */
  function renderPicker(container, selectedId, onSelect) {
    if (!container) return;
    container.replaceChildren();
    var note = document.createElement("p");
    note.className = "tt-avatar-note";
    note.textContent = "Anyone can choose any avatar, no wahala — pick the one that feels like you, the one your padi will recognise on the leaderboard.";
    container.append(note);
    GROUPS.forEach(function (group) {
      var heading = document.createElement("h4");
      heading.className = "tt-avatar-group";
      heading.textContent = group.label;
      container.append(heading);
      var grid = document.createElement("div");
      grid.className = "tt-avatar-grid";
      grid.setAttribute("role", "group");
      grid.setAttribute("aria-label", group.label + " — avatars to choose from");
      AVATARS.filter(function (a) { return a.group === group.id; })
        .forEach(function (a) {
          var button = document.createElement("button");
          button.type = "button";
          button.className = "tt-avatar-choice";
          button.title = a.label;
          button.setAttribute("aria-label", "Choose " + a.label + " as your avatar");
          button.setAttribute("aria-pressed", String(a.id === selectedId));
          var art = document.createElement("span");
          art.className = "tt-avatar-art";
          art.innerHTML = svg(a);
          var label = document.createElement("span");
          label.className = "tt-avatar-label";
          label.textContent = a.label;
          button.append(art, label);
          button.addEventListener("click", function () { onSelect(a.id); });
          grid.append(button);
        });
      container.append(grid);
    });
  }

  window.ThinkTankAvatars = {
    list: AVATARS, groups: GROUPS, byId: byId, svg: svg,
    renderPicker: renderPicker
  };
  /* Compatibility with the profile page's earlier names. */
  window.PROFILE_AVATARS = AVATARS;
  window.avatarSvg = svg;
})();
