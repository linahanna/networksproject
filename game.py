import tkinter as tk
from tkinter import messagebox
from network import client

PLAYER_COLORS = {
    1: "#B01919",   
    2: "#061974",   
    3: "#147E04",   
    4: "#C3AB1C",   
}

def get_color(pid):
    return PLAYER_COLORS.get(pid, "#888888")

class GameScreen:
    GRID_SIZE = 10  
    CELL_SIZE = 48
    WINDOW_W = 950
    WINDOW_H = 820

    def __init__(self, root, player_id):
        self.root = root
        self.player_id = player_id

        self.root.title("GRID CLASH")
        self.root.geometry(f"{self.WINDOW_W}x{self.WINDOW_H}")
        self.root.configure(bg="#0f172a")
        self.root.resizable(True, True)

        self.grid = [[-1] * self.GRID_SIZE for _ in range(self.GRID_SIZE)]
        self.build_ui()

        client.on_grid_update = self.update_grid
        client.on_game_over = self.game_over

    def build_ui(self):
        # Title
        tk.Label(self.root, text="GRID CLASH",
                 font=("Helvetica", 44, "bold"),
                 fg="white", bg="#0f172a").pack(pady=(25, 5))
        id_frame = tk.Frame(self.root, bg="#1e293b", relief="raised", bd=4)
        id_frame.pack(pady=(25, 15), padx=40, fill="x")
        tk.Label(id_frame,
                 text=f"YOU ARE PLAYER {self.player_id}",
                 font=("Helvetica", 28, "bold"),
                 fg=get_color(self.player_id), bg="#1e293b").pack(pady=12)
        tk.Label(self.root,
                 text="Claim cells faster than your opponent!",
                 font=("Helvetica", 16),
                 fg="#94a3b8", bg="#0f172a").pack(pady=(0, 25))

        main = tk.Frame(self.root, bg="#0f172a")
        main.pack(fill="both", expand=True, padx=35, pady=10)

        # scores panel
        score_panel = tk.Frame(main, bg="#1e293b", width=340, height=500)
        score_panel.pack(side="left", padx=(0, 50))
        score_panel.pack_propagate(False)  

        tk.Label(score_panel, text="Scores",
                 font=("Helvetica", 26, "bold"),
                 fg="white", bg="#1e293b").pack(pady=(35, 25))

        self.score_labels = {}

        for pid in range(1, 5):
            row = tk.Frame(score_panel, bg="#1e293b")
            row.pack(pady=18, padx=35, fill="x")

            # Player name + score
            label = tk.Label(row,
                             text=f"{pid}. Player {pid}     0",
                             font=("Helvetica", 20),
                             fg=get_color(pid), bg="#1e293b")
            label.pack(side="left", fill="x", expand=True)

            self.score_labels[pid] = label


        self.remaining_label = tk.Label(score_panel,
                                        text="25 cells remaining",
                                        font=("Helvetica", 18),
                                        fg="#94a3b8", bg="#1e293b")
        self.remaining_label.pack(pady=(40, 20))

        # grid
        canvas_size = self.GRID_SIZE * self.CELL_SIZE
        self.canvas = tk.Canvas(main,
                                width=canvas_size,
                                height=canvas_size,
                                bg="white",
                                highlightthickness=0)
        self.canvas.pack(side="right", padx=30)

        self.cells = {}
        for y in range(self.GRID_SIZE):
            for x in range(self.GRID_SIZE):
                x0 = x * self.CELL_SIZE
                y0 = y * self.CELL_SIZE
                x1 = x0 + self.CELL_SIZE
                y1 = y0 + self.CELL_SIZE

                rect = self.canvas.create_rectangle(
                    x0, y0, x1, y1,
                    fill="white",
                    outline="#e2e8f0",
                    width=2
                )
                self.cells[(x, y)] = rect

        self.canvas.bind("<Button-1>", self.on_click)

    def on_click(self, event):
        x = event.x // self.CELL_SIZE
        y = event.y // self.CELL_SIZE

        if 0 <= x < self.GRID_SIZE and 0 <= y < self.GRID_SIZE:
            if self.grid[y][x] == -1:
                client.click(x, y)

    def update_grid(self, new_grid):
        self.grid = new_grid
        self.root.after(0, self.render_grid)

    def render_grid(self):
        claimed = 0
        scores = {}

        for y in range(self.GRID_SIZE):
            for x in range(self.GRID_SIZE):
                owner = self.grid[y][x]
                color = "white" if owner == -1 else get_color(owner)
                self.canvas.itemconfig(self.cells[(x, y)], fill=color)

                if owner != -1:
                    claimed += 1
                    scores[owner] = scores.get(owner, 0) + 1

        # Update scores 
        for pid in range(1, 5):
            s = scores.get(pid, 0)
            self.score_labels[pid].config(text=f"{pid}. Player {pid}     {s}")

        self.remaining_label.config(text=f"{(self.GRID_SIZE*self.GRID_SIZE) - claimed} cells remaining")

    def game_over(self, winner_id):
        msg = "YOU WON!" if winner_id == self.player_id else f"Player {winner_id} WINS!"
        messagebox.showinfo("GAME OVER", msg)


def start(player_id):
    root = tk.Tk()
    GameScreen(root, player_id)
    root.mainloop()