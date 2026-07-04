"""Entry point for the speaker service node."""

import rclpy

from .node import SpeakerServiceNode


def main(args=None):
    rclpy.init(args=args)
    node = SpeakerServiceNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    except Exception:
        # A signal can tear down the rcl context while spin() is blocked,
        # surfacing as RCLError / ExternalShutdownException. Suppress it only
        # when the context really is gone; re-raise genuine runtime errors.
        if rclpy.ok():
            raise
    finally:
        node.shutdown_worker()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
