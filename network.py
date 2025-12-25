
class ClientProxy:

    def __init__(self):
        self._on_grid_update = None
        self._on_game_over = None
        self._actual_client = None

    @property
    def on_grid_update(self):
        return self._on_grid_update
    
    @on_grid_update.setter
    def on_grid_update(self, value):
        self._on_grid_update = value
        if self._actual_client:
            self._actual_client.on_grid_update = value

    @property
    def on_game_over(self):
        return self._on_game_over
    
    @on_game_over.setter
    def on_game_over(self, value):
        self._on_game_over = value
        if self._actual_client:
            self._actual_client.on_game_over = value

    def set_actual_client(self, client_wrapper):
        self._actual_client = client_wrapper
        if self._on_grid_update:
            client_wrapper.on_grid_update = self._on_grid_update
        if self._on_game_over:
            client_wrapper.on_game_over = self._on_game_over

    def click(self, x, y):
        if self._actual_client:
            return self._actual_client.click(x, y)
        else:
            print("No actual client set yet")

    def leave(self):
        if self._actual_client:
            return self._actual_client.leave()
        else:
            print("No actual client set yet")


client = ClientProxy()
