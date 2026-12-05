import unittest
from types import SimpleNamespace

from chessworkshop.board import START,square
from chessworkshop.terminal_board import Layout,Table,render


class Screen:
    def __init__(self,height,width):
        self.height,self.width=height,width
    def erase(self):
        self.lines=[[" "]*self.width for _ in range(self.height)]
    def refresh(self):
        pass
    def getmaxyx(self):
        return self.height,self.width
    def addnstr(self,y,x,text,limit,style):
        shown=text[:limit]
        self.lines[y][x:x+len(shown)]=shown
    def text(self):
        return "\n".join("".join(line) for line in self.lines)


class TerminalLayoutTests(unittest.TestCase):
    def setUp(self):
        self.table=Table(SimpleNamespace(fen=START,seed=1,black="active",white="active"))

    def test_hitboxes_follow_resized_board(self):
        for height,width in ((17,37),(24,80),(36,120)):
            layout=Layout(height,width)
            for row in range(8):
                for col in range(8):
                    x=3+(col+1)*layout.cell-1
                    y=2+(row+1)*layout.rows-1
                    self.assertEqual(layout.hit(x,y),(7-row)*8+col)
            self.assertIsNone(layout.hit(3,layout.bottom))

    def test_view_shows_name_moves_and_check(self):
        screen=Screen(24,80)
        self.table.select(square("e2"))
        render(screen,self.table,{})
        self.assertIn("e2  White pawn",screen.text())
        self.assertIn("e3 e4",screen.text())
        self.assertIn("Knight",screen.text())
        self.table.select(square("e4"))
        render(screen,self.table,{})
        self.assertIn("Black to move",screen.text())
        self.assertIn("1. e4",screen.text())

    def test_promotion_clicks_present_four_pieces(self):
        layout=Layout(24,80)
        self.assertEqual([a for _,_,a in layout.buttons(True)],list("qrbn"))

    def test_playback_displays_each_move_and_respects_controls(self):
        self.table.limit = 4
        self.table.command("auto")
        screen = Screen(24, 80)
        render(screen, self.table, {})
        self.assertIn("White ", self.table.notice)
        self.assertIn("→", screen.text())
        self.assertIn("[Pause]", screen.text())
        self.table.command("pause")
        self.assertEqual(len(self.table.game.history), 1)
        self.table.command("step")
        self.assertEqual(self.table.playback, "paused")
        self.assertEqual(len(self.table.game.history), 2)
        self.assertIn("Black ", self.table.notice)
        self.table.command("resume")
        self.assertEqual(self.table.playback, "running")
        self.table.command("finish")
        self.assertEqual(len(self.table.game.history), 4)
        self.assertIsNone(self.table.playback)
        self.assertIn("simulation limit", self.table.notice)
