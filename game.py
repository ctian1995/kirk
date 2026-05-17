import math
import random

import pyglet
from pyglet import shapes
from pyglet.window import key


WIDTH = 900
HEIGHT = 600
HUD_H = 52

PLAYER_SPEED = 310
ENEMY_SPEED = 145
ENEMY_SPEED_STEP = 10

PLAYER_RADIUS = 20
ENEMY_RADIUS = 17
PARTICLE_RADIUS = 2

SLASH_RANGE = 72
SLASH_COOLDOWN = 0.24
SLASH_ACTIVE_TIME = 0.10

ULTIMATE_MAX = 100
ULTIMATE_GAIN_PER_KILL = 20
ULTIMATE_GAIN_PER_SEC = 5
ULTIMATE_DURATION = 1.6
ULTIMATE_SWORD_SPAWN = 0.05

SPAWN_INTERVAL = 0.82
PARTICLE_LIFE = 0.42
LEVEL_CLEAR_DELAY = 1.4
BASE_ENEMIES_PER_LEVEL = 5
ENEMIES_PER_LEVEL_STEP = 2

BACKGROUND_TILE = 42


def clamp(value, low, high):
    return max(low, min(high, value))


def length(dx, dy):
    return math.hypot(dx, dy)


def normalized(dx, dy):
    dist = length(dx, dy)
    if dist == 0:
        return 0.0, 0.0
    return dx / dist, dy / dist


class Entity:
    def __init__(self, x, y, radius, color):
        self.x = float(x)
        self.y = float(y)
        self.radius = radius
        self.color = color
        self.hp = 1
        self.speed = ENEMY_SPEED
        self.kind = "enemy"


class Particle:
    def __init__(self, x, y, vx, vy, color, life=PARTICLE_LIFE, radius=PARTICLE_RADIUS):
        self.x = float(x)
        self.y = float(y)
        self.vx = float(vx)
        self.vy = float(vy)
        self.life = life
        self.color = color
        self.radius = radius


class SwordShard:
    def __init__(self, x, y, vx, vy, color=(235, 244, 255)):
        self.x = float(x)
        self.y = float(y)
        self.vx = float(vx)
        self.vy = float(vy)
        self.life = 0.9
        self.color = color
        self.angle = math.atan2(vy, vx)


class SlashEffect:
    def __init__(self):
        self.life = SLASH_ACTIVE_TIME


class Game:
    def __init__(self):
        self.window = pyglet.window.Window(WIDTH, HEIGHT, "古街剑客 - 万剑归宗", resizable=False)
        self.window.push_handlers(self)

        self.keys = key.KeyStateHandler()
        self.window.push_handlers(self.keys)

        self.score_label = pyglet.text.Label(
            "",
            x=16,
            y=HEIGHT - 24,
            anchor_x="left",
            anchor_y="center",
            font_name="Arial",
            font_size=14,
            color=(246, 239, 221, 255),
        )

        self.help_label = pyglet.text.Label(
            "WASD/方向键移动  Space出剑  K万剑归宗  R重开  Esc退出",
            x=WIDTH // 2,
            y=18,
            anchor_x="center",
            anchor_y="center",
            font_name="Arial",
            font_size=12,
            color=(223, 213, 190, 255),
        )

        self.ultimate_label = pyglet.text.Label(
            "大招",
            x=WIDTH - 274,
            y=HEIGHT - 27,
            anchor_x="right",
            anchor_y="center",
            font_name="Arial",
            font_size=12,
            color=(246, 239, 221, 255),
        )

        self.flash_label = pyglet.text.Label(
            "",
            x=WIDTH // 2,
            y=HEIGHT // 2 + 122,
            anchor_x="center",
            anchor_y="center",
            font_name="Arial",
            font_size=24,
            color=(255, 228, 138, 255),
        )

        self.center_label = pyglet.text.Label(
            "",
            x=WIDTH // 2,
            y=HEIGHT // 2,
            anchor_x="center",
            anchor_y="center",
            font_name="Arial",
            font_size=26,
            color=(255, 245, 220, 255),
        )

        self.reset()
        pyglet.clock.schedule_interval(self.update, 1 / 60)

    def reset(self):
        self.player = Entity(WIDTH / 2, (HEIGHT + HUD_H) / 2, PLAYER_RADIUS, (198, 168, 98))
        self.player.hp = 6
        self.player_facing_x = 1.0
        self.player_facing_y = 0.0

        self.enemies = []
        self.particles = []
        self.shards = []
        self.slash = None

        self.score = 0
        self.ultimate = 0
        self.ultimate_active = 0.0
        self.ultimate_spawn_timer = 0.0

        self.level = 1
        self.level_spawned = 0
        self.level_target = 0
        self.level_cleared_timer = 0.0
        self.level_complete = False
        self.spawn_interval = SPAWN_INTERVAL

        self.game_over = False
        self.spawn_timer = 0.0
        self.slash_cooldown = 0.0
        self.slash_timer = 0.0
        self.flash_text = ""
        self.flash_timer = 0.0

        self.left_buildings = [
            {"x": 28 + i * 52, "h": random.choice((170, 190, 210, 230))}
            for i in range(4)
        ]
        self.right_buildings = [
            {"x": WIDTH - 74 - i * 52, "h": random.choice((170, 190, 210, 230))}
            for i in range(4)
        ]
        self.sign_posts = [40 + i * 90 for i in range(9)]
        self.begin_level(1)

    def begin_level(self, level):
        self.level = level
        self.level_target = BASE_ENEMIES_PER_LEVEL + (level - 1) * ENEMIES_PER_LEVEL_STEP
        self.level_spawned = 0
        self.level_cleared_timer = 0.0
        self.level_complete = False
        self.spawn_timer = 0.0
        self.spawn_interval = max(0.30, SPAWN_INTERVAL - (level - 1) * 0.05)
        self.center_label.text = f"第 {level} 关"
        self.center_label.font_size = 26

    def spawn_enemy(self):
        side = random.choice(("top", "bottom", "left", "right"))
        if side == "top":
            x, y = random.randint(0, WIDTH), HEIGHT - HUD_H - 1
        elif side == "bottom":
            x, y = random.randint(0, WIDTH), HUD_H + 2
        elif side == "left":
            x, y = 1, random.randint(HUD_H + 6, HEIGHT - HUD_H - 2)
        else:
            x, y = WIDTH - 1, random.randint(HUD_H + 6, HEIGHT - HUD_H - 2)
        enemy = Entity(x, y, ENEMY_RADIUS, (169, 74, 117))
        enemy.kind = "enemy"
        enemy.hp = 1 + (self.level - 1) // 2
        enemy.speed = ENEMY_SPEED + (self.level - 1) * ENEMY_SPEED_STEP
        self.enemies.append(enemy)

    def add_particles(self, x, y, color, count=10, force=220):
        for _ in range(count):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(force * 0.35, force)
            vx = math.cos(ang) * spd
            vy = math.sin(ang) * spd
            self.particles.append(Particle(x, y, vx, vy, color))

    def set_flash(self, text, duration=0.18, color=(255, 230, 170, 255)):
        self.flash_text = text
        self.flash_timer = duration

    def gain_ultimate(self, amount):
        self.ultimate = min(ULTIMATE_MAX, self.ultimate + amount)

    def kill_enemy(self, enemy):
        if enemy in self.enemies:
            self.enemies.remove(enemy)
            self.score += 10
            self.gain_ultimate(ULTIMATE_GAIN_PER_KILL)
            self.add_particles(enemy.x, enemy.y, (255, 216, 136), count=12, force=260)

    def advance_level_if_ready(self, dt):
        if self.game_over:
            return
        if self.level_complete:
            self.level_cleared_timer -= dt
            if self.level_cleared_timer <= 0:
                self.begin_level(self.level + 1)
            return

        if self.level_spawned < self.level_target:
            self.spawn_timer += dt
            if self.spawn_timer >= self.spawn_interval:
                self.spawn_timer = 0.0
                self.spawn_enemy()
                self.level_spawned += 1

        if self.level_spawned >= self.level_target and not self.enemies:
            self.level_complete = True
            self.level_cleared_timer = LEVEL_CLEAR_DELAY
            self.set_flash(f"第 {self.level} 关通过", 0.9)
            self.center_label.text = f"第 {self.level} 关通过"
            self.center_label.font_size = 26

    def slash_attack(self):
        if self.game_over or self.slash_cooldown > 0 or self.ultimate_active > 0:
            return

        self.slash = SlashEffect()
        self.slash_timer = SLASH_ACTIVE_TIME
        self.slash_cooldown = SLASH_COOLDOWN
        self.set_flash("拔剑！", 0.16)

        facing_x = self.player_facing_x
        facing_y = self.player_facing_y

        hits = []
        for enemy in self.enemies:
            dx = enemy.x - self.player.x
            dy = enemy.y - self.player.y
            dist = length(dx, dy)
            if dist <= SLASH_RANGE + enemy.radius:
                nx, ny = normalized(dx, dy)
                facing_dot = nx * facing_x + ny * facing_y
                if facing_dot > 0.18:
                    enemy.hp -= 1
                    self.add_particles(enemy.x, enemy.y, (255, 216, 136), count=8, force=280)
                    if enemy.hp <= 0:
                        hits.append(enemy)

        for enemy in hits:
            self.kill_enemy(enemy)

    def activate_ultimate(self):
        if self.game_over or self.ultimate < ULTIMATE_MAX or self.ultimate_active > 0:
            return

        self.ultimate = 0
        self.ultimate_active = ULTIMATE_DURATION
        self.ultimate_spawn_timer = 0.0
        self.set_flash("万剑归宗！", 0.55)
        self.add_particles(self.player.x, self.player.y, (240, 248, 255), count=20, force=340)

    def update_player(self, dt):
        dx = 0
        dy = 0
        if self.keys[key.W] or self.keys[key.UP]:
            dy += 1
        if self.keys[key.S] or self.keys[key.DOWN]:
            dy -= 1
        if self.keys[key.A] or self.keys[key.LEFT]:
            dx -= 1
        if self.keys[key.D] or self.keys[key.RIGHT]:
            dx += 1

        if dx or dy:
            nx, ny = normalized(dx, dy)
            self.player_facing_x = nx
            self.player_facing_y = ny
            self.player.x += nx * PLAYER_SPEED * dt
            self.player.y += ny * PLAYER_SPEED * dt

        self.player.x = clamp(self.player.x, self.player.radius + 8, WIDTH - self.player.radius - 8)
        self.player.y = clamp(self.player.y, HUD_H + self.player.radius + 4, HEIGHT - self.player.radius - 10)

    def update_enemies(self, dt):
        for enemy in list(self.enemies):
            dx = self.player.x - enemy.x
            dy = self.player.y - enemy.y
            nx, ny = normalized(dx, dy)
            enemy.x += nx * ENEMY_SPEED * dt
            enemy.y += ny * ENEMY_SPEED * dt

            if length(dx, dy) <= self.player.radius + enemy.radius:
                self.player.hp -= 1
                self.add_particles(self.player.x, self.player.y, (238, 178, 122), count=12, force=240)
                self.kill_enemy(enemy)
                if self.player.hp <= 0:
                    self.game_over = True
                    self.center_label.text = "GAME OVER\n按 R 重新开始"
                    self.center_label.font_size = 28
                    break

    def update_particles(self, dt):
        alive = []
        for particle in self.particles:
            particle.life -= dt
            particle.x += particle.vx * dt
            particle.y += particle.vy * dt
            particle.vx *= 0.93
            particle.vy *= 0.93
            if particle.life > 0:
                alive.append(particle)
        self.particles = alive

    def update_shards(self, dt):
        alive = []
        for shard in self.shards:
            shard.life -= dt
            shard.x += shard.vx * dt
            shard.y += shard.vy * dt
            shard.angle = math.atan2(shard.vy, shard.vx)

            hit_enemy = None
            for enemy in self.enemies:
                if length(shard.x - enemy.x, shard.y - enemy.y) <= enemy.radius + 3:
                    enemy.hp -= 1
                    self.add_particles(enemy.x, enemy.y, (245, 250, 255), count=6, force=300)
                    hit_enemy = enemy
                    break
            if hit_enemy is not None:
                if hit_enemy.hp <= 0:
                    self.kill_enemy(hit_enemy)
                shard.life = 0

            if shard.life > 0 and -10 <= shard.x <= WIDTH + 10 and HUD_H - 10 <= shard.y <= HEIGHT + 10:
                alive.append(shard)
        self.shards = alive

    def spawn_ultimate_shards(self):
        count = 12
        for i in range(count):
            ang = (i / count) * math.tau + random.uniform(-0.08, 0.08)
            radius = random.uniform(80, 160)
            sx = self.player.x + math.cos(ang) * radius
            sy = self.player.y + math.sin(ang) * radius * 0.65

            if self.enemies:
                target = min(self.enemies, key=lambda e: length(e.x - sx, e.y - sy))
                tx, ty = target.x, target.y
            else:
                tx = self.player.x + math.cos(ang) * 260
                ty = self.player.y + math.sin(ang) * 260

            vx, vy = normalized(tx - sx, ty - sy)
            speed = random.uniform(360, 520)
            self.shards.append(SwordShard(sx, sy, vx * speed, vy * speed))

        self.add_particles(self.player.x, self.player.y, (240, 248, 255), count=18, force=380)

    def update(self, dt):
        if self.keys[key.ESCAPE]:
            self.window.close()
            return

        if self.game_over:
            if self.keys[key.R]:
                self.reset()
            return

        if self.keys[key.SPACE] and not self.level_complete:
            self.slash_attack()
        if self.keys[key.K] and not self.level_complete:
            self.activate_ultimate()

        if self.slash_cooldown > 0:
            self.slash_cooldown = max(0.0, self.slash_cooldown - dt)
        if self.slash_timer > 0:
            self.slash_timer = max(0.0, self.slash_timer - dt)
        if self.ultimate_active > 0:
            self.ultimate_active = max(0.0, self.ultimate_active - dt)
            self.ultimate_spawn_timer += dt
            if self.ultimate_spawn_timer >= ULTIMATE_SWORD_SPAWN:
                self.ultimate_spawn_timer = 0.0
                self.spawn_ultimate_shards()
        if self.flash_timer > 0:
            self.flash_timer = max(0.0, self.flash_timer - dt)
            if self.flash_timer == 0:
                self.flash_text = ""

        self.gain_ultimate(ULTIMATE_GAIN_PER_SEC * dt)

        self.advance_level_if_ready(dt)
        if self.level_complete:
            self.update_particles(dt)
            self.update_shards(dt)
            return

        self.update_player(dt)
        self.update_enemies(dt)
        self.update_particles(dt)
        self.update_shards(dt)

        self.score_label.text = (
            f"HP: {self.player.hp}    SCORE: {self.score}    关卡: {self.level}    气：{int(self.ultimate)} / {ULTIMATE_MAX}"
        )

    def draw_background(self):
        pyglet.gl.glClearColor(0.14, 0.11, 0.09, 1.0)
        self.window.clear()

        sky = shapes.Rectangle(0, HUD_H, WIDTH, HEIGHT - HUD_H, color=(32, 24, 21))
        sky.draw()
        dusk = shapes.Rectangle(0, HEIGHT - 220, WIDTH, 220, color=(56, 39, 30))
        dusk.opacity = 90
        dusk.draw()

        for x in range(0, WIDTH, BACKGROUND_TILE):
            tile = shapes.Rectangle(x, HUD_H, BACKGROUND_TILE, BACKGROUND_TILE, color=(78, 61, 42))
            tile.opacity = 120 if (x // BACKGROUND_TILE) % 2 == 0 else 95
            tile.draw()

        road_y = HUD_H + 38
        road_h = HEIGHT - HUD_H - 82
        road = shapes.Rectangle(0, road_y, WIDTH, road_h, color=(61, 50, 41))
        road.draw()
        for x in range(0, WIDTH, 28):
            seam = shapes.Line(x, road_y, x, road_y + road_h, thickness=1, color=(88, 73, 61))
            seam.draw()
        for y in range(road_y + 18, road_y + road_h, 28):
            seam = shapes.Line(0, y, WIDTH, y, thickness=1, color=(88, 73, 61))
            seam.draw()

        self.draw_buildings()
        self.draw_lanterns()
        self.draw_street_details()

    def draw_buildings(self):
        left_color = (54, 39, 31)
        right_color = (58, 41, 34)
        roof_color = (34, 23, 20)
        window_color = (211, 178, 99)
        for i, item in enumerate(self.left_buildings):
            h = item["h"]
            x = item["x"]
            building = shapes.Rectangle(x, HUD_H + 58, 46, h, color=left_color)
            building.draw()
            roof = shapes.Rectangle(x - 4, HUD_H + 58 + h - 12, 54, 12, color=roof_color)
            roof.draw()
            for j in range(3):
                wx = x + 9
                wy = HUD_H + 78 + j * 46
                win = shapes.Rectangle(wx, wy, 10, 18, color=window_color)
                win.opacity = 130 if (i + j) % 2 == 0 else 90
                win.draw()

            xr = self.right_buildings[i]["x"]
            h = self.right_buildings[i]["h"]
            building_r = shapes.Rectangle(xr, HUD_H + 58, 46, h, color=right_color)
            building_r.draw()
            roof_r = shapes.Rectangle(xr - 4, HUD_H + 58 + h - 12, 54, 12, color=roof_color)
            roof_r.draw()
            for j in range(3):
                wx = xr + 9
                wy = HUD_H + 78 + j * 46
                win = shapes.Rectangle(wx, wy, 10, 18, color=window_color)
                win.opacity = 120 if (i + j) % 2 == 1 else 85
                win.draw()

    def draw_lanterns(self):
        lantern_color = (216, 90, 58)
        glow_color = (255, 202, 120)
        for i, x in enumerate((126, 268, 452, 612, 778)):
            pole = shapes.Rectangle(x, HEIGHT - 168, 4, 118, color=(40, 28, 22))
            pole.draw()
            beam = shapes.Rectangle(x - 18, HEIGHT - 72, 40, 4, color=(40, 28, 22))
            beam.draw()
            cord = shapes.Line(x, HEIGHT - 72, x, HEIGHT - 98, thickness=2, color=(64, 48, 38))
            cord.draw()
            glow = shapes.Circle(x, HEIGHT - 110, 18, color=glow_color)
            glow.opacity = 58
            glow.draw()
            lantern = shapes.Circle(x, HEIGHT - 110, 12, color=lantern_color)
            lantern.draw()

    def draw_street_details(self):
        for x in range(18, WIDTH, 74):
            stone = shapes.Rectangle(x, HUD_H + 22, 32, 10, color=(95, 78, 66))
            stone.opacity = 115
            stone.draw()
        for x in self.sign_posts:
            stump = shapes.Rectangle(x, HUD_H + 72, 10, 28, color=(43, 30, 22))
            stump.draw()
            sign = shapes.Rectangle(x - 12, HUD_H + 92, 34, 12, color=(186, 144, 70))
            sign.opacity = 185
            sign.draw()

    def draw_entities(self):
        for particle in self.particles:
            alpha = int(255 * max(0.0, particle.life / PARTICLE_LIFE))
            dot = shapes.Circle(particle.x, particle.y, particle.radius, color=particle.color)
            dot.opacity = alpha
            dot.draw()

        for shard in self.shards:
            dx = math.cos(shard.angle)
            dy = math.sin(shard.angle)
            blade = shapes.Line(
                shard.x - dx * 10,
                shard.y - dy * 10,
                shard.x + dx * 10,
                shard.y + dy * 10,
                thickness=4,
                color=(245, 250, 255),
            )
            blade.draw()
            guard = shapes.Line(
                shard.x - dy * 4,
                shard.y + dx * 4,
                shard.x + dy * 4,
                shard.y - dx * 4,
                thickness=2,
                color=(192, 170, 86),
            )
            guard.draw()

        for enemy in self.enemies:
            self.draw_human_enemy(enemy)

        self.draw_player()
        self.draw_attack_fx()

    def draw_human_enemy(self, enemy):
        body_color = enemy.color
        skin_color = (232, 198, 158)
        hair_color = (52, 34, 29)
        cloth_color = (126, 48, 87)
        leg_color = (72, 45, 41)
        sword_color = (224, 228, 233)

        torso = shapes.Rectangle(enemy.x - 8, enemy.y - 4, 16, 22, color=cloth_color)
        torso.draw()
        head = shapes.Circle(enemy.x, enemy.y + 18, 8, color=skin_color)
        head.draw()
        hair = shapes.Rectangle(enemy.x - 9, enemy.y + 21, 18, 5, color=hair_color)
        hair.draw()
        left_arm = shapes.Line(enemy.x - 7, enemy.y + 10, enemy.x - 20, enemy.y + 0, thickness=5, color=skin_color)
        right_arm = shapes.Line(enemy.x + 7, enemy.y + 10, enemy.x + 20, enemy.y + 2, thickness=5, color=skin_color)
        left_arm.draw()
        right_arm.draw()
        left_leg = shapes.Line(enemy.x - 4, enemy.y - 4, enemy.x - 10, enemy.y - 22, thickness=5, color=leg_color)
        right_leg = shapes.Line(enemy.x + 4, enemy.y - 4, enemy.x + 10, enemy.y - 22, thickness=5, color=leg_color)
        left_leg.draw()
        right_leg.draw()
        sword = shapes.Line(enemy.x + 10, enemy.y + 2, enemy.x + 28, enemy.y + 16, thickness=3, color=sword_color)
        sword.draw()
        hilt = shapes.Line(enemy.x + 7, enemy.y + 0, enemy.x + 13, enemy.y + 7, thickness=2, color=body_color)
        hilt.draw()

    def draw_player(self):
        p = self.player
        skin_color = (237, 212, 176)
        hair_color = (36, 24, 20)
        cloth_color = (213, 181, 95)
        outer_color = (87, 66, 46)
        leg_color = (63, 44, 38)
        sword_color = (243, 248, 255)
        guard_color = (191, 160, 74)

        torso = shapes.Rectangle(p.x - 11, p.y - 7, 22, 28, color=outer_color)
        torso.draw()
        robe = shapes.Rectangle(p.x - 9, p.y - 2, 18, 18, color=cloth_color)
        robe.draw()
        head = shapes.Circle(p.x, p.y + 21, 9, color=skin_color)
        head.draw()
        hair = shapes.Rectangle(p.x - 10, p.y + 24, 20, 5, color=hair_color)
        hair.draw()
        topknot = shapes.Circle(p.x + 3, p.y + 30, 4, color=hair_color)
        topknot.draw()

        left_arm = shapes.Line(p.x - 8, p.y + 9, p.x - 24, p.y - 4, thickness=5, color=skin_color)
        right_arm = shapes.Line(p.x + 7, p.y + 9, p.x + 20, p.y - 8, thickness=5, color=skin_color)
        left_arm.draw()
        right_arm.draw()

        left_leg = shapes.Line(p.x - 4, p.y - 8, p.x - 10, p.y - 28, thickness=5, color=leg_color)
        right_leg = shapes.Line(p.x + 4, p.y - 8, p.x + 10, p.y - 28, thickness=5, color=leg_color)
        left_leg.draw()
        right_leg.draw()

        sword_dir_x = self.player_facing_x
        sword_dir_y = self.player_facing_y
        sword_base_x = p.x + sword_dir_x * 14
        sword_base_y = p.y + sword_dir_y * 14
        blade_x2 = p.x + sword_dir_x * 48
        blade_y2 = p.y + sword_dir_y * 48
        blade = shapes.Line(sword_base_x, sword_base_y, blade_x2, blade_y2, thickness=4, color=sword_color)
        blade.draw()
        guard = shapes.Line(
            p.x + sword_dir_y * 6,
            p.y - sword_dir_x * 6,
            p.x - sword_dir_y * 6,
            p.y + sword_dir_x * 6,
            thickness=3,
            color=guard_color,
        )
        guard.draw()

    def draw_attack_fx(self):
        p = self.player
        if self.slash_timer > 0:
            fx = shapes.Circle(p.x, p.y, SLASH_RANGE, color=(255, 228, 138))
            fx.opacity = 54
            fx.draw()
            fx2 = shapes.Circle(p.x, p.y, SLASH_RANGE + 16, color=(255, 248, 224))
            fx2.opacity = 24
            fx2.draw()

        if self.ultimate_active > 0:
            halo = shapes.Circle(p.x, p.y, 72, color=(244, 249, 255))
            halo.opacity = 38
            halo.draw()

            for i in range(10):
                ang = (i / 10) * math.tau + self.ultimate_active * 4.0
                rx = p.x + math.cos(ang) * 54
                ry = p.y + math.sin(ang) * 34
                shard = shapes.Line(
                    rx - math.cos(ang) * 14,
                    ry - math.sin(ang) * 14,
                    rx + math.cos(ang) * 14,
                    ry + math.sin(ang) * 14,
                    thickness=3,
                    color=(245, 250, 255),
                )
                shard.draw()

    def draw_ui(self):
        self.score_label.draw()
        self.help_label.draw()

        bar_x = WIDTH - 250
        bar_y = HEIGHT - 34
        bar_bg = shapes.Rectangle(bar_x, bar_y, 220, 14, color=(67, 54, 45))
        bar_bg.draw()
        bar = shapes.Rectangle(bar_x, bar_y, 220 * (self.ultimate / ULTIMATE_MAX), 14, color=(245, 196, 92))
        bar.draw()
        self.ultimate_label.x = bar_x - 24
        self.ultimate_label.y = bar_y + 7
        self.ultimate_label.draw()

        if self.game_over:
            box = shapes.Rectangle(WIDTH // 2 - 220, HEIGHT // 2 - 82, 440, 164, color=(0, 0, 0))
            box.opacity = 150
            box.draw()
            self.center_label.draw()
        elif self.level_complete:
            box = shapes.Rectangle(WIDTH // 2 - 220, HEIGHT // 2 - 70, 440, 140, color=(0, 0, 0))
            box.opacity = 130
            box.draw()
            self.center_label.draw()
        elif self.flash_text:
            self.flash_label.text = self.flash_text
            self.flash_label.draw()

    def on_key_press(self, symbol, modifiers):
        if symbol == key.SPACE and not self.game_over and not self.level_complete:
            self.slash_attack()
        elif symbol == key.K and not self.game_over and not self.level_complete:
            self.activate_ultimate()
        elif symbol == key.R and (self.game_over or self.level_complete):
            self.reset()
        elif symbol == key.ESCAPE:
            self.window.close()

    def on_draw(self):
        self.draw_background()
        self.draw_entities()
        self.draw_ui()


def main():
    Game()
    pyglet.app.run()


if __name__ == "__main__":
    main()
