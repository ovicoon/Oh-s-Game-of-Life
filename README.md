# Oh's Game of Life

[First Demo](https://drive.proton.me/urls/ZXXSK67X54#xCwDntCyqERW)

[Second Demo](https://drive.proton.me/urls/3QBYAN6QYG#E6bGyOf8d3NC)

## Simulation

Glucose and salt are represented as per-cell concentrations and diffuse
deterministically across the grid. Active pumps transfer concentration from
their tile to the neighboring tile in the configured direction; despawners
remove concentration. Concentration is shown as a translucent color overlay,
including on cells and other map objects.

Press **G** to view glucose or **H** to view salt.

Water is stored per blood-flow cell, supplied by regular pumps (not active
pumps or substance spawners), and removed at despawners. Narrower channels
have less capacity, so accumulated water raises local pressure.
Pressure-driven water and solute movement follows blood flow or moves sideways;
it never flows upstream. Water pressure is not shown as a color overlay. Hover
over a grid cell to inspect its object, salt and glucose concentrations, and
water pressure.
