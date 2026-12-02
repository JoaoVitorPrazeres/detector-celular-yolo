import threading

from app.services.frame_publisher import FramePublisher


def test_publisher_returns_latest_frame_and_increments_version() -> None:
    publisher = FramePublisher()

    assert publisher.latest() is None
    assert publisher.publish(b"first") == 1
    assert publisher.publish(b"second") == 2
    assert publisher.latest() == (2, b"second")


def test_publisher_waits_until_a_new_frame_is_published() -> None:
    publisher = FramePublisher()
    received: list[tuple[int, bytes] | None] = []

    waiter = threading.Thread(
        target=lambda: received.append(publisher.wait_for_frame(timeout=1))
    )
    waiter.start()
    publisher.publish(b"frame")
    waiter.join(timeout=1)

    assert not waiter.is_alive()
    assert received == [(1, b"frame")]


def test_publisher_wait_times_out_without_a_new_frame() -> None:
    publisher = FramePublisher()
    publisher.publish(b"frame")

    assert publisher.wait_for_frame(after_version=1, timeout=0.01) is None
