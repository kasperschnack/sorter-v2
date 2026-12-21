import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


module_path = Path(__file__).resolve().parents[1] / "machine_platform" / "control_board.py"
spec = importlib.util.spec_from_file_location("control_board_discovery_under_test", module_path)
assert spec is not None and spec.loader is not None
control_board = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = control_board
spec.loader.exec_module(control_board)


class ControlBoardDiscoveryTests(unittest.TestCase):
    def test_retry_follows_reconnected_board_to_new_port(self):
        self._check_reconnect([["/dev/ttyACM0"], ["/dev/ttyACM1"]])

    def test_retry_survives_gap_before_board_reappears(self):
        self._check_reconnect([["/dev/ttyACM0"], [], ["/dev/ttyACM1"]])

    def _check_reconnect(self, port_lists):
        bus = Mock()
        bus.scan_devices.return_value = [0]
        board = SimpleNamespace(
            identity=SimpleNamespace(device_name="board", family="test", role="distribution"),
            logical_stepper_names=("carousel",),
        )
        with (
            patch.object(control_board, "MCUBus") as bus_class,
            patch.object(control_board, "SorterInterface"),
            patch.object(control_board, "SorterInterfaceControlBoard", return_value=board),
            patch.object(control_board.time, "sleep"),
        ):
            bus_class.enumerate_buses.side_effect = port_lists
            bus_class.side_effect = [FileNotFoundError("port disappeared"), bus]

            boards = control_board.discover_control_boards(
                SimpleNamespace(logger=Mock()),
                required_stepper_names=["carousel"],
                attempts=len(port_lists),
            )

            self.assertEqual([board], boards)
            self.assertEqual(
                ["/dev/ttyACM0", "/dev/ttyACM1"],
                [call.kwargs["port"] for call in bus_class.call_args_list],
            )
            self.assertEqual(len(port_lists), bus_class.enumerate_buses.call_count)


if __name__ == "__main__":
    unittest.main()
