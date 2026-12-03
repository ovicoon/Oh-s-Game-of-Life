from collections import deque
import json
from pathlib import Path
import pygame

# =========================================================
# 설정 (Configuration)
# =========================================================

WIDTH, HEIGHT = 800, 600
GRID_SIZE = 15.0  # 기본 그리드 크기 (줌에 따라 변경됨)
COLS = 100
ROWS = 100
FPS = 60

# 색상 (Colors)
COLOR_BG = (20, 20, 20)
COLOR_BLOOD = (60, 25, 25)
COLOR_GRID = (40, 40, 40)
COLOR_CELL = (100, 100, 120)
COLOR_SPAWNER_GLUCOSE = (46, 204, 113)  # 포도당 생성기 (초록색)
COLOR_SPAWNER_SODIUM = (241, 196, 15)  # 소금 생성기 (노란색)
COLOR_DESPAWNER = (231, 76, 60)
COLOR_PUMP = (155, 89, 182)
COLOR_ACTIVE_PUMP = (52, 152, 219)
COLOR_SOLID_WALL = (70, 70, 80)

# 농도 시각화 색상 (Concentration Colors)
COLOR_SODIUM = (241, 196, 15)  # 소금/나트륨 (노란색)
COLOR_GLUCOSE = (52, 152, 219)  # 포도당 (파란색)

DIRECTIONS_4 = [
    (-1, 0),
    (1, 0),
    (0, -1),
    (0, 1),
]

DIRECTION_MAP = {
    "left": (-1, 0),
    "right": (1, 0),
    "up": (0, -1),
    "down": (0, 1),
}

DEFAULT_ACTIVE_PUMP_DIRECTION = "right"
DIFFUSION_RATE = 0.2
PUMP_TRANSFER_RATE = 0.3
WATER_SOURCE_RATE = 0.1
BASE_BLOOD_FLOW_RATE = 0.1
PRESSURE_FLOW_RATE = 0.15

# 생성기 농도 공급량 (Concentration added per frame)
SODIUM_SOURCE_RATE = 0.3
GLUCOSE_SOURCE_RATE = 0.01


# =========================================================
# 클래스 (Classes)
# =========================================================


class ActivePump:
    def __init__(self, x, y, direction):
        self.x = x
        self.y = y
        self.direction = direction
        self.dx, self.dy = DIRECTION_MAP[direction]


# =========================================================
# 공통 함수 (Common Functions)
# =========================================================


def in_bounds(x, y):
    return 0 <= x < COLS and 0 <= y < ROWS


def load_map_from_json():
    path = Path(__file__).resolve().parent / "map.json"

    if not path.exists():
        print("map.json not found.")
        return None, []

    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        grid = data.get("grid")

        if data.get("cols") != COLS or data.get("rows") != ROWS:
            print(f"Map size mismatch. Required: {COLS}x{ROWS}")
            return None, []

        if (
            not isinstance(grid, list)
            or len(grid) != COLS
            or not all(
                isinstance(column, list) and len(column) == ROWS for column in grid
            )
        ):
            print("Invalid grid data format in map.json.")
            return None, []

        for x in range(COLS):
            for y in range(ROWS):
                if (
                    not isinstance(grid[x][y], int)
                    or isinstance(grid[x][y], bool)
                    or grid[x][y] not in range(8)
                ):
                    print(f"Invalid tile value: ({x}, {y}) = {grid[x][y]}")
                    return None, []

        settings = data.get("active_pumps", [])
        if not isinstance(settings, list):
            print("active_pumps must be an array.")
            return None, []

        print(f"Map loaded successfully: {path.name} (Size: {COLS}x{ROWS})")
        return grid, settings

    except (OSError, json.JSONDecodeError) as exc:
        print(f"Failed to read map file: {exc}")
        return None, []

    except Exception as exc:
        print(f"Error loading map: {exc}")
        return None, []


def load_active_pumps(grid, settings):
    directions_by_position = {}

    for item in settings:
        try:
            x = item["x"]
            y = item["y"]
            direction = item["direction"]

            if (
                not isinstance(x, int)
                or isinstance(x, bool)
                or not isinstance(y, int)
                or isinstance(y, bool)
            ):
                continue
            if not in_bounds(x, y) or grid[x][y] != 6:  # 능동수송 펌프 ID (6)
                continue
            if not isinstance(direction, str):
                continue

            direction = direction.lower()
            if direction not in DIRECTION_MAP:
                continue

            directions_by_position[(x, y)] = direction
        except (KeyError, TypeError):
            pass

    active_pumps = []
    for x in range(COLS):
        for y in range(ROWS):
            if grid[x][y] != 6:
                continue
            direction = directions_by_position.get(
                (x, y), DEFAULT_ACTIVE_PUMP_DIRECTION
            )
            active_pumps.append(ActivePump(x, y, direction))

    pump_map = {(pump.x, pump.y): pump for pump in active_pumps}
    print(f"Loaded {len(active_pumps)} active pumps.")
    return active_pumps, pump_map


# =========================================================
# BFS 거리 계산 (Distance Map Calculation)
# =========================================================


def build_distance_map(grid, despawner_coords):
    distance_map = [[float("inf") for _ in range(ROWS)] for _ in range(COLS)]
    queue = deque()

    for x, y in despawner_coords:
        distance_map[x][y] = 0
        queue.append((x, y))

    while queue:
        cx, cy = queue.popleft()
        current_distance = distance_map[cx][cy]

        for dx, dy in DIRECTIONS_4:
            nx = cx + dx
            ny = cy + dy

            if not in_bounds(nx, ny):
                continue
            if grid[nx][ny] == 1 or grid[nx][ny] == 7:  # 세포막 또는 단단한 벽
                continue

            if distance_map[nx][ny] == float("inf"):
                distance_map[nx][ny] = current_distance + 1
                queue.append((nx, ny))

    return distance_map


def build_diffusion_edges(grid):
    edges = []

    for x in range(COLS):
        for y in range(ROWS):
            if grid[x][y] == 7:
                continue

            index = x * ROWS + y
            if x + 1 < COLS and grid[x + 1][y] != 7:
                edges.append((index, index + ROWS))
            if y + 1 < ROWS and grid[x][y + 1] != 7:
                edges.append((index, index + 1))

    return edges


def build_pressure_model(grid, distance_map):
    capacities = [0.0] * (COLS * ROWS)
    flow_directions = [(0, 0)] * (COLS * ROWS)
    flow_edges = []
    blood_flow_edges = []

    def is_flow_cell(x, y):
        return (
            in_bounds(x, y)
            and grid[x][y] not in (1, 7)
            and distance_map[x][y] != float("inf")
        )

    for x in range(COLS):
        for y in range(ROWS):
            if not is_flow_cell(x, y):
                continue

            index = x * ROWS + y
            current_distance = distance_map[x][y]
            if current_distance == 0:
                capacities[index] = 1.0
                continue

            best_distance = current_distance
            for dx, dy in DIRECTIONS_4:
                nx, ny = x + dx, y + dy
                if is_flow_cell(nx, ny) and distance_map[nx][ny] < best_distance:
                    best_distance = distance_map[nx][ny]
                    flow_directions[index] = (dx, dy)

    for x in range(COLS):
        for y in range(ROWS):
            index = x * ROWS + y
            flow_dx, flow_dy = flow_directions[index]
            if flow_dx == 0 and flow_dy == 0:
                continue

            side_directions = ((-flow_dy, flow_dx), (flow_dy, -flow_dx))
            side_neighbors = []
            for dx, dy in side_directions:
                nx, ny = x + dx, y + dy
                if is_flow_cell(nx, ny):
                    side_neighbors.append((nx, ny))

            # The same water volume creates more pressure in a narrower channel.
            capacities[index] = 1.0 + len(side_neighbors)
            forward_x, forward_y = x + flow_dx, y + flow_dy
            if not is_flow_cell(forward_x, forward_y):
                continue

            forward_index = forward_x * ROWS + forward_y
            blood_flow_edges.append((index, forward_index))
            for nx, ny in [(forward_x, forward_y)] + side_neighbors:
                target_index = nx * ROWS + ny
                target_dx, target_dy = flow_directions[target_index]
                move_dx, move_dy = nx - x, ny - y
                if (
                    distance_map[nx][ny] == 0
                    or move_dx * target_dx + move_dy * target_dy >= 0
                ):
                    flow_edges.append((index, target_index))

    return capacities, flow_edges, blood_flow_edges


# =========================================================
# 렌더링 (Rendering)
# =========================================================


def draw_direction_triangle(screen, x, y, dx, dy, camera_x, camera_y, grid_size):
    cx = camera_x + x * grid_size + grid_size / 2
    cy = camera_y + y * grid_size + grid_size / 2

    scale = grid_size / 20.0
    tip = (cx + dx * 7 * scale, cy + dy * 7 * scale)
    px = -dy
    py = dx
    base_x = cx - dx * 4 * scale
    base_y = cy - dy * 4 * scale
    left = (base_x + px * 5 * scale, base_y + py * 5 * scale)
    right = (base_x - px * 5 * scale, base_y - py * 5 * scale)

    pygame.draw.polygon(screen, (40, 40, 40), [tip, left, right])


def draw_hover_tooltip(
    screen,
    grid,
    distance_map,
    glucose_concentration,
    sodium_concentration,
    water,
    water_capacities,
    font,
    mouse_pos,
    camera_x,
    camera_y,
    grid_size,
):
    mouse_x, mouse_y = mouse_pos
    if not (0 <= mouse_x < WIDTH and 0 <= mouse_y < HEIGHT):
        return

    x = int((mouse_x - camera_x) // grid_size)
    y = int((mouse_y - camera_y) // grid_size)
    if not in_bounds(x, y):
        return

    cell_type = grid[x][y]
    cell_names = {
        0: "Blood vessel" if distance_map[x][y] != float("inf") else "Empty space",
        1: "Cell membrane",
        2: "Glucose spawner",
        3: "Salt spawner",
        4: "Despawner",
        5: "Pump",
        6: "Active pump",
        7: "Solid wall",
    }
    index = x * ROWS + y
    capacity = water_capacities[index]
    water_pressure = water[index] / capacity if capacity > 0 else 0.0
    lines = [
        f"Object: {cell_names[cell_type]}",
        f"Salt concentration: {sodium_concentration[index]:.3f}",
        f"Glucose concentration: {glucose_concentration[index]:.3f}",
        f"Water pressure: {water_pressure:.3f}",
    ]

    rendered_lines = [font.render(line, True, (245, 245, 245)) for line in lines]
    padding = 8
    line_height = max(line.get_height() for line in rendered_lines)
    tooltip_width = max(line.get_width() for line in rendered_lines) + padding * 2
    tooltip_height = line_height * len(rendered_lines) + padding * 2
    tooltip_x = mouse_x + 12
    tooltip_y = mouse_y + 12
    if tooltip_x + tooltip_width > WIDTH:
        tooltip_x = mouse_x - tooltip_width - 12
    if tooltip_y + tooltip_height > HEIGHT:
        tooltip_y = mouse_y - tooltip_height - 12
    tooltip_x = max(0, tooltip_x)
    tooltip_y = max(0, tooltip_y)

    tooltip_rect = pygame.Rect(tooltip_x, tooltip_y, tooltip_width, tooltip_height)
    pygame.draw.rect(screen, (24, 24, 30), tooltip_rect)
    pygame.draw.rect(screen, (210, 210, 220), tooltip_rect, 1)
    for line_index, rendered_line in enumerate(rendered_lines):
        screen.blit(
            rendered_line,
            (tooltip_x + padding, tooltip_y + padding + line_index * line_height),
        )


def draw_world(
    screen,
    grid,
    distance_map,
    active_pump_map,
    glucose_concentration,
    sodium_concentration,
    water,
    water_capacities,
    selected_substance,
    font,
    tooltip_font,
    camera_x,
    camera_y,
    grid_size,
):
    screen.fill(COLOR_BG)
    substance_color = COLOR_GLUCOSE if selected_substance == "glucose" else COLOR_SODIUM
    concentrations = (
        glucose_concentration
        if selected_substance == "glucose"
        else sodium_concentration
    )
    overlay = pygame.Surface(
        (int(grid_size) + 1, int(grid_size) + 1),
        pygame.SRCALPHA,
    )
    start_x = max(0, int(-camera_x / grid_size))
    start_y = max(0, int(-camera_y / grid_size))
    end_x = max(start_x, min(COLS, int((WIDTH - camera_x) / grid_size) + 1))
    end_y = max(start_y, min(ROWS, int((HEIGHT - camera_y) / grid_size) + 1))

    for x in range(start_x, end_x):
        for y in range(start_y, end_y):
            rx = camera_x + x * grid_size
            ry = camera_y + y * grid_size

            rect = pygame.Rect(
                int(rx),
                int(ry),
                int(grid_size) + 1,
                int(grid_size) + 1,
            )
            cell_type = grid[x][y]

            if cell_type == 0 and distance_map[x][y] != float("inf"):
                pygame.draw.rect(screen, COLOR_BLOOD, rect)
            elif cell_type == 1:
                pygame.draw.rect(screen, COLOR_CELL, rect)
            elif cell_type == 2:
                pygame.draw.rect(screen, COLOR_SPAWNER_GLUCOSE, rect)
            elif cell_type == 3:
                pygame.draw.rect(screen, COLOR_SPAWNER_SODIUM, rect)
            elif cell_type == 4:
                pygame.draw.rect(screen, COLOR_DESPAWNER, rect)
            elif cell_type == 5:
                pygame.draw.rect(screen, COLOR_PUMP, rect)
            elif cell_type == 6:
                pygame.draw.rect(screen, COLOR_ACTIVE_PUMP, rect)
            elif cell_type == 7:
                pygame.draw.rect(screen, COLOR_SOLID_WALL, rect)
            else:
                pygame.draw.rect(screen, COLOR_GRID, rect, 1)

            concentration = concentrations[x * ROWS + y]
            if concentration > 0:
                alpha = min(220, int(220 * concentration))
                overlay.fill((*substance_color, alpha))
                screen.blit(overlay, rect.topleft)

            if cell_type == 6:
                pump = active_pump_map.get((x, y))
                if pump is not None:
                    draw_direction_triangle(
                        screen, x, y, pump.dx, pump.dy, camera_x, camera_y, grid_size
                    )

    label = "Glucose (G)" if selected_substance == "glucose" else "Salt (H)"
    pygame.draw.rect(screen, COLOR_BG, (8, 8, 150, 28))
    screen.blit(font.render(f"Showing: {label}", True, (235, 235, 235)), (12, 12))

    draw_hover_tooltip(
        screen,
        grid,
        distance_map,
        glucose_concentration,
        sodium_concentration,
        water,
        water_capacities,
        tooltip_font,
        pygame.mouse.get_pos(),
        camera_x,
        camera_y,
        grid_size,
    )

    pygame.display.flip()


def apply_active_pumps(concentration, grid, active_pumps):
    updated = concentration.copy()
    changes = [0.0] * len(concentration)

    for pump in active_pumps:
        target_x = pump.x + pump.dx
        target_y = pump.y + pump.dy
        if not in_bounds(target_x, target_y) or grid[target_x][target_y] == 7:
            continue

        source_index = pump.x * ROWS + pump.y
        target_index = target_x * ROWS + target_y
        available = max(
            0.0,
            concentration[source_index] + changes[source_index],
        )
        amount = min(
            available * PUMP_TRANSFER_RATE,
            available,
        )
        changes[source_index] -= amount
        changes[target_index] += amount

    for index, change in enumerate(changes):
        updated[index] = max(0.0, min(1.0, updated[index] + change))
    return updated


def diffuse_concentration(concentration, diffusion_edges):
    updated = concentration.copy()

    for source_index, target_index in diffusion_edges:
        transfer = (
            concentration[source_index] - concentration[target_index]
        ) * DIFFUSION_RATE
        updated[source_index] -= transfer
        updated[target_index] += transfer
    return updated


def advance_water(
    water,
    source_indices,
    sink_indices,
    capacities,
    flow_edges,
    blood_flow_edges,
):
    available_water = water.copy()
    for index in source_indices:
        if capacities[index] > 0:
            available_water[index] = min(
                capacities[index],
                available_water[index] + WATER_SOURCE_RATE,
            )

    blood_water = available_water.copy()
    blood_flows = []
    for source_index, target_index in blood_flow_edges:
        amount = available_water[source_index] * BASE_BLOOD_FLOW_RATE
        blood_flows.append((source_index, target_index, amount))
        blood_water[source_index] -= amount
        blood_water[target_index] += amount

    pressure = [0.0] * len(water)
    for index, capacity in enumerate(capacities):
        if capacity > 0:
            pressure[index] = blood_water[index] / capacity

    updated = blood_water.copy()
    pressure_flows = []
    for source_index, target_index in flow_edges:
        pressure_difference = pressure[source_index] - pressure[target_index]
        if pressure_difference <= 0:
            continue

        amount = pressure_difference * PRESSURE_FLOW_RATE
        pressure_flows.append((source_index, target_index, amount))
        updated[source_index] -= amount
        updated[target_index] += amount

    for index in sink_indices:
        updated[index] = 0.0

    return updated, available_water, blood_flows, blood_water, pressure_flows


def apply_flow_transport(concentration, water, flows):
    updated = concentration.copy()
    changes = [0.0] * len(concentration)
    remaining = [max(0.0, value) for value in concentration]

    for source_index, target_index, water_amount in flows:
        source_water = water[source_index]
        if source_water <= 0:
            continue

        desired_amount = concentration[source_index] * water_amount / source_water
        amount = min(desired_amount, remaining[source_index])
        if amount <= 0:
            continue

        changes[source_index] -= amount
        changes[target_index] += amount
        remaining[source_index] -= amount

    for index, change in enumerate(changes):
        updated[index] = max(0.0, min(1.0, updated[index] + change))
    return updated


def update_concentration(
    concentration,
    grid,
    spawner_coords,
    despawner_coords,
    active_pumps,
    source_rate,
    diffusion_edges,
    blood_water,
    blood_flows,
    pressure_water,
    pressure_flows,
):
    for x, y in spawner_coords:
        index = x * ROWS + y
        concentration[index] += min(source_rate, max(0.0, 1.0 - concentration[index]))

    concentration = apply_active_pumps(concentration, grid, active_pumps)
    concentration = apply_flow_transport(concentration, blood_water, blood_flows)
    concentration = apply_flow_transport(concentration, pressure_water, pressure_flows)
    concentration = diffuse_concentration(concentration, diffusion_edges)

    for x, y in despawner_coords:
        concentration[x * ROWS + y] = 0.0

    for index in range(len(concentration)):
        concentration[index] = max(0.0, min(1.0, concentration[index]))

    return concentration


# =========================================================
# 메인 시뮬레이션 (Main Simulation Loop)
# =========================================================


def run_simulation():
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Oh's Game Of Life")
    clock = pygame.time.Clock()

    grid, active_pump_settings = load_map_from_json()

    if grid is None:
        print("Starting with an empty map.")
        grid = [[0 for _ in range(ROWS)] for _ in range(COLS)]
        active_pump_settings = []

    glucose_spawner_coords = []
    sodium_spawner_coords = []
    despawner_coords = []
    water_pump_coords = []

    for x in range(COLS):
        for y in range(ROWS):
            cell_type = grid[x][y]
            if cell_type == 2:
                glucose_spawner_coords.append((x, y))
            elif cell_type == 3:
                sodium_spawner_coords.append((x, y))
            elif cell_type == 4:
                despawner_coords.append((x, y))
            elif cell_type == 5:
                water_pump_coords.append((x, y))

    if not glucose_spawner_coords and not sodium_spawner_coords:
        glucose_spawner_coords.append((0, ROWS // 2))

    if not despawner_coords:
        despawner_coords.append((COLS - 1, ROWS // 2))

    active_pumps, active_pump_map = load_active_pumps(
        grid,
        active_pump_settings,
    )
    distance_map = build_distance_map(
        grid,
        despawner_coords,
    )
    diffusion_edges = build_diffusion_edges(grid)
    water_capacities, pressure_edges, blood_flow_edges = build_pressure_model(
        grid,
        distance_map,
    )

    glucose_concentration = [0.0] * (COLS * ROWS)
    sodium_concentration = [0.0] * (COLS * ROWS)
    water = [1.0 if capacity > 0 else 0.0 for capacity in water_capacities]
    water_source_indices = [x * ROWS + y for x, y in water_pump_coords]
    water_sink_indices = [x * ROWS + y for x, y in despawner_coords]
    for index in water_sink_indices:
        water[index] = 0.0
    running = True
    selected_substance = "glucose"

    grid_size = 15.0
    font = pygame.font.Font(None, 24)
    tooltip_font = pygame.font.Font(None, 20)
    camera_x = 0.0
    camera_y = 0.0
    panning = False
    pan_start_pos = (0, 0)

    while running:
        clock.tick(FPS)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_g:
                    selected_substance = "glucose"
                elif event.key == pygame.K_h:
                    selected_substance = "sodium"

            elif event.type == pygame.MOUSEWHEEL:
                mx, my = pygame.mouse.get_pos()
                old_grid_size = grid_size
                if event.y > 0:
                    grid_size = min(60.0, grid_size + 2.0)
                elif event.y < 0:
                    grid_size = max(5.0, grid_size - 2.0)

                world_x = (mx - camera_x) / old_grid_size
                world_y = (my - camera_y) / old_grid_size
                camera_x = mx - world_x * grid_size
                camera_y = my - world_y * grid_size

            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 2:
                    panning = True
                    pan_start_pos = event.pos

            elif event.type == pygame.MOUSEBUTTONUP:
                if event.button == 2:
                    panning = False

            elif event.type == pygame.MOUSEMOTION:
                if panning:
                    mx, my = event.pos
                    dx = mx - pan_start_pos[0]
                    dy = my - pan_start_pos[1]
                    camera_x += dx
                    camera_y += dy
                    pan_start_pos = (mx, my)

        (
            water,
            blood_water,
            blood_flows,
            pressure_water,
            pressure_flows,
        ) = advance_water(
            water,
            water_source_indices,
            water_sink_indices,
            water_capacities,
            pressure_edges,
            blood_flow_edges,
        )
        glucose_concentration = update_concentration(
            glucose_concentration,
            grid,
            glucose_spawner_coords,
            despawner_coords,
            active_pumps,
            GLUCOSE_SOURCE_RATE,
            diffusion_edges,
            blood_water,
            blood_flows,
            pressure_water,
            pressure_flows,
        )
        sodium_concentration = update_concentration(
            sodium_concentration,
            grid,
            sodium_spawner_coords,
            despawner_coords,
            active_pumps,
            SODIUM_SOURCE_RATE,
            diffusion_edges,
            blood_water,
            blood_flows,
            pressure_water,
            pressure_flows,
        )

        draw_world(
            screen,
            grid,
            distance_map,
            active_pump_map,
            glucose_concentration,
            sodium_concentration,
            water,
            water_capacities,
            selected_substance,
            font,
            tooltip_font,
            camera_x,
            camera_y,
            grid_size,
        )

    pygame.quit()


if __name__ == "__main__":
    run_simulation()
