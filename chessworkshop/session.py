"""Human and computer turns on a shared Game instance."""

from dataclasses import dataclass

from .players import STYLES, choose


@dataclass(frozen=True)
class Seat:
    human_white: bool
    opponent: str

    def __post_init__(self):
        if self.opponent not in STYLES:
            raise ValueError("Unknown computer style")

    def computer_turn(self, game):
        return game.board.white != self.human_white and game.result() is None

    def reply(self, game, rng):
        if not self.computer_turn(game):
            return None
        if game.claims():
            game.claim()
            return "Computer claims " + game.result().reason
        move = choose(game, self.opponent, rng)
        game.play(move)
        return "Computer played " + game.history[-1][1]

    def take_back(self, game):
        if not game.history:
            raise ValueError("No move to take back")
        # Return to the last position from which the human made a decision.
        target = len(game.history) - 1
        while target > 0 and game.positions[target].white != self.human_white:
            target -= 1
        if game.positions[target].white != self.human_white:
            raise ValueError("You have not made a move yet")
        while len(game.history) > target:
            game.undo()


def create_seat(opponent, side):
    if opponent is None:
        return None
    if side not in ("white", "black"):
        raise ValueError("Choose white or black")
    return Seat(side == "white", opponent)
