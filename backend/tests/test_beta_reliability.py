import struct
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from diagnostics import DiagnosticStream
from live_viewer.frame_file import build_frame_file, read_frame_file
from live_viewer.outputs import DiskSpaceGuard, save_frame_file
from live_viewer.packets import SonarFrameAssembler, MAX_FRAME_BYTES
from network_recovery import NetworkRecovery, HEAD_IP, GLS_IP


def chunk(frame, data=b'x', total=100, offset=0, stream=0x60044):
    return struct.pack('<7I', 0x904, 20 + len(data), stream, frame, total, offset, len(data)) + data


def test_incomplete_frames_bound_memory_without_any_successful_frames():
    assembler = SonarFrameAssembler(max_frames=4, max_bytes=10)
    for frame in range(10000):
        assembler.add_payload(chunk(frame, b'1234'))
        assert len(assembler.parts) <= 4
        assert assembler.buffered_bytes <= 10
    assert assembler.buffered_bytes == sum(len(part) for parts in assembler.parts.values() for part in parts.values())
    assert assembler.add_payload(chunk(10000, total=MAX_FRAME_BYTES + 1)) is None
    assert all(key[1] != 10000 for key in assembler.parts)


def test_assembler_expiry_reset_wrap_and_reordered_chunks():
    clock = [0]
    assembler = SonarFrameAssembler(clock=lambda: clock[0], expiry_seconds=2)
    assembler.add_payload(chunk(1000, b'old', total=10))
    clock[0] = 3
    assembler.add_payload(b'invalid')
    assert not assembler.parts and assembler.buffered_bytes == 0
    assembler.add_payload(chunk(0xffffffff, b'old', total=10))
    jpeg = b'\xff\xd8new\xff\xd9'
    assert assembler.add_payload(chunk(1, jpeg[3:], len(jpeg), 3)) is None
    assert not any(key[1] == 0xffffffff for key in assembler.parts)
    assert assembler.add_payload(chunk(1, jpeg[:3], len(jpeg))) == (1, jpeg, b'')
    assert not assembler.parts and assembler.buffered_bytes == 0


def test_overlapping_chunks_do_not_count_as_complete():
    assembler = SonarFrameAssembler()
    assert assembler.add_payload(chunk(2, b'abcdefgh', 10)) is None
    assert assembler.add_payload(chunk(2, b'bcdefghi', 10, 1)) is None
    assert len(assembler.parts) == 1


def sonar_jpeg(value=0, shape=(511, 512)):
    """A JPEG standing in for one received from the sonar."""
    encoded, data = cv2.imencode('.jpg', np.full(shape, value, np.uint8))
    assert encoded
    return data.tobytes()


def test_frame_file_keeps_the_sonar_jpeg_and_metadata_and_still_decodes():
    jpeg, prejpg = sonar_jpeg(90), bytes(range(256)) * 14 + b'tail'
    data = build_frame_file(jpeg, prejpg, 0xFFFFFFFF, 1797634402.375142, 18.25, -3.5, 0.75, 'min')
    frame = read_frame_file(data)
    assert frame.jpeg == jpeg and frame.prejpg == prejpg and frame.image_intact
    assert (frame.frame_id, frame.capture_time) == (0xFFFFFFFF, 1797634402.375142)
    assert (frame.temperature_c, frame.tilt_degrees, frame.roll_degrees) == (18.25, -3.5, 0.75)
    assert frame.requested_range == 'min'
    # Ordinary decoders ignore the additions and see the same pixels.
    np.testing.assert_array_equal(
        cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE),
        cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_GRAYSCALE))

    unknown = read_frame_file(build_frame_file(jpeg, b'', 7, 1.0, requested_range=60))
    assert unknown.requested_range == 60.0 and unknown.prejpg == b''
    assert (unknown.temperature_c, unknown.tilt_degrees, unknown.roll_degrees) == (None, None, None)
    assert read_frame_file(jpeg) is None and read_frame_file(b'not a jpeg') is None
    with pytest.raises(ValueError):
        build_frame_file(b'not a jpeg', b'', 1, 1.0)
    with pytest.raises(ValueError):
        build_frame_file(jpeg, bytes(70000), 1, 1.0)


def test_frame_file_survives_damage_to_one_metadata_copy_and_reports_image_damage():
    jpeg, prejpg = sonar_jpeg(90), b'pre-jpeg block' * 50
    data = build_frame_file(jpeg, prejpg, 12, 5.5, 20.0)
    first_copy = slice(6, 6 + 60)
    damaged = bytearray(data)
    damaged[first_copy] = bytes(60)
    frame = read_frame_file(bytes(damaged))
    assert frame.jpeg == jpeg and frame.prejpg == prejpg and frame.image_intact

    truncated = read_frame_file(data[:-40])  # second copy lost, first intact
    assert truncated.jpeg == jpeg and truncated.image_intact

    damaged = bytearray(data)
    damaged[len(data) // 2] ^= 0xFF
    frame = read_frame_file(bytes(damaged))
    assert frame.prejpg == prejpg and frame.capture_time == 5.5
    assert not frame.image_intact

    damaged = bytearray(data)
    damaged[first_copy] = bytes(60)
    damaged[-30] ^= 0xFF
    assert read_frame_file(bytes(damaged)) is None


def test_repeated_frame_ids_keep_both_frames(tmp_path):
    for value in (10, 20):
        save_frame_file(tmp_path, 1, sonar_jpeg(value, (2, 3)), b'', value)
    frames = [read_frame_file(path.read_bytes()) for path in tmp_path.glob('frame_000001*.jpg')]
    assert sorted(frame.capture_time for frame in frames) == [10, 20]
    assert sorted(frame.jpeg for frame in frames) == sorted(sonar_jpeg(value, (2, 3)) for value in (10, 20))
    assert len(list(tmp_path.iterdir())) == 2


def test_write_failure_does_not_publish_a_partial_frame(tmp_path, monkeypatch):
    def fail(self, _data):
        self.touch()
        raise OSError('volume disconnected')
    monkeypatch.setattr(Path, 'write_bytes', fail)
    with pytest.raises(OSError, match='volume disconnected'):
        save_frame_file(tmp_path, 1, sonar_jpeg(), b'', 1)
    assert not list(tmp_path.iterdir())


def test_warp_script_reads_frame_files_without_a_separate_metadata_file(tmp_path):
    from live_viewer.warp_polar_to_xy import iter_jobs, polar_jpeg_to_xy
    prejpg = bytearray(68 + 16 * 4)
    struct.pack_into('<16f', prejpg, 68, *np.linspace(-1.3, 1.3, 16))
    encoded, jpeg = cv2.imencode('.jpg', np.tile(np.arange(32, dtype=np.uint8) * 8, (16, 1)))
    save_frame_file(tmp_path, 3, jpeg.tobytes(), bytes(prejpg), 1.0)
    jobs = list(iter_jobs(tmp_path, None, tmp_path / 'xy'))
    assert [(job[0].name, job[1].name) for job in jobs] == [('frame_000003.jpg',) * 2]
    out = polar_jpeg_to_xy(*jobs[0], out_width=64, out_height=64)
    assert cv2.imread(str(out)).any()


def test_storage_guard_checks_space_and_removal_without_recreating_volume(tmp_path, monkeypatch):
    volume = tmp_path / 'drive'
    volume.mkdir()
    guard = DiskSpaceGuard([volume / 'frames'], reserve_bytes=100)
    monkeypatch.setattr('live_viewer.outputs.shutil.disk_usage', lambda _: SimpleNamespace(free=99))
    with pytest.raises(OSError, match='disk space'):
        guard.check(force=True)
    volume.rmdir()
    with pytest.raises(OSError, match='disconnected'):
        guard.check(force=True)
    assert not volume.exists()


def test_storage_guard_detects_volume_replacement(tmp_path, monkeypatch):
    guard = DiskSpaceGuard([tmp_path])
    original = Path.stat
    def stat(path, **kwargs):
        result = original(path, **kwargs)
        return SimpleNamespace(st_dev=result.st_dev + 1) if path == tmp_path else result
    monkeypatch.setattr(Path, 'stat', stat)
    with pytest.raises(OSError, match='changed'):
        guard.check(force=True)


def test_logs_rotate_and_preserve_previous_launch(tmp_path):
    path = tmp_path / 'controller.log'
    path.write_text('previous launch\n')
    stream = DiagnosticStream(path)
    stream.handler.maxBytes = 100
    for i in range(100):
        stream.write(f'event {i:03d} ' + 'x' * 60 + '\n')
    stream.flush()
    stream.handler.close()
    assert 'event 099' in path.read_text()
    assert len(list(tmp_path.iterdir())) == 5
    assert all(path.stat().st_size <= 100 for path in tmp_path.iterdir())
    next_launch = DiagnosticStream(path)
    next_launch.write('next launch\n')
    next_launch.flush()
    next_launch.handler.close()
    assert 'event 099' in ''.join(path.read_text() for path in tmp_path.iterdir())


class FakeNetwork:
    def __init__(self):
        self.addresses = {GLS_IP: '0xffffff00', '192.168.1.5': '0xffffff00'}
        self.neighbor = '00:11:22:33:44:55'
        self.commands = []
        self.missing = False

    def run(self, command, **kwargs):
        self.commands.append(command)
        stdout = ''
        code = 0
        if command[0] == 'ifconfig':
            if self.missing:
                return SimpleNamespace(returncode=1, stdout='', stderr='no such interface')
            if len(command) == 2:
                stdout = '\n'.join(f'inet {ip} netmask {mask}' for ip, mask in self.addresses.items())
            elif command[2] == '-alias':
                self.addresses.pop(command[3], None)
            else:
                self.addresses[command[3]] = command[5]
        elif command[:2] == ['arp', '-n']:
            if self.neighbor:
                stdout = f'({GLS_IP}) at {self.neighbor} on en9 permanent'
            else:
                code = 1
        elif command[:2] == ['arp', '-s']:
            self.neighbor = command[3]
        elif command[:2] == ['arp', '-d']:
            self.neighbor = None
        return SimpleNamespace(returncode=code, stdout=stdout, stderr='')


def test_network_recovery_survives_process_loss_and_preserves_other_addresses(tmp_path, monkeypatch):
    network = FakeNetwork()
    monkeypatch.setattr('network_recovery.subprocess.run', network.run)
    journal = tmp_path / 'network.json'
    recovery = NetworkRecovery(journal)
    recovery.begin('en9')
    recovery.mark_address('gls_removed')
    network.addresses.pop(GLS_IP)
    recovery.mark_address('head_added')
    network.addresses[HEAD_IP] = '0xffff0000'
    recovery.prepare_neighbor('en9', 'aa:bb:cc:dd:ee:ff')
    network.neighbor = 'aa:bb:cc:dd:ee:ff'
    # New instance simulates an interrupted process followed by recovery.
    NetworkRecovery(journal).restore()
    assert network.addresses == {GLS_IP: '0xffffff00', '192.168.1.5': '0xffffff00'}
    assert network.neighbor == '00:11:22:33:44:55'
    assert not journal.exists()
    NetworkRecovery(journal).restore()  # idempotent


def test_recovery_keeps_journal_for_unplugged_adapter_and_does_not_remove_user_changes(tmp_path, monkeypatch):
    network = FakeNetwork()
    network.addresses[HEAD_IP] = '0xffff0000'  # preexisting address
    monkeypatch.setattr('network_recovery.subprocess.run', network.run)
    journal = tmp_path / 'network.json'
    recovery = NetworkRecovery(journal)
    recovery.begin('en9')
    recovery.prepare_neighbor('en9', 'aa:bb:cc:dd:ee:ff')
    network.neighbor = 'ab:cd:ef:01:23:45'  # changed by another tool
    network.missing = True
    with pytest.raises(RuntimeError, match='no such interface'):
        recovery.restore()
    assert journal.exists()
    network.missing = False
    recovery.restore()
    assert HEAD_IP in network.addresses
    assert network.neighbor == 'ab:cd:ef:01:23:45'


def test_failed_image_encoding_leaves_no_partial_final_image(tmp_path, monkeypatch):
    from live_viewer.outputs import write_image_atomic
    def fail(path, _image):
        Path(path).write_bytes(b'partial')
        return False
    monkeypatch.setattr(cv2, 'imwrite', fail)
    with pytest.raises(RuntimeError, match='could not write'):
        write_image_atomic(tmp_path / 'snapshot.png', np.zeros((2, 2), np.uint8))
    assert not list(tmp_path.iterdir())


def test_video_is_published_only_after_finalization(tmp_path, monkeypatch):
    from live_viewer.recording import RecordingState
    opened = []
    class Writer:
        def write(self, image):
            pass
        def release(self):
            opened[0].write_bytes(b'finalized')
    def make(path, *_):
        opened.append(path)
        path.write_bytes(b'incomplete')
        return Writer()
    monkeypatch.setattr('live_viewer.recording.make_video_writer', make)
    state = RecordingState(tmp_path / 'video.mp4', 20, 'sonar', requested=True)
    assert state.record(np.zeros((2, 2, 3), np.uint8)) is None
    assert opened[0].name == 'video.inprogress.mp4'
    assert not (tmp_path / 'video.mp4').exists()
    state.stop()
    assert (tmp_path / 'video.mp4').read_bytes() == b'finalized'
    assert not opened[0].exists()


@pytest.mark.parametrize('failure', ['disk space exhausted', 'volume disconnected'])
def test_storage_failure_stops_recording_but_capture_continues_and_error_persists(tmp_path, monkeypatch, failure):
    from live_viewer import live_viewer as viewer
    from live_viewer.web import BrowserViewerState
    frames = []
    browser = []
    writers = []
    class Guard:
        free_bytes = 1000000000
        def __init__(self, *_):
            self.checks = 0
        def check(self, force=False):
            self.checks += 1
            if self.checks > 1:
                raise OSError(failure)
    class Browser:
        address = ('127.0.0.1', 0)
        def __init__(self, *_):
            self.state = BrowserViewerState()
            self.state.actions.put({'type': 'set_gain', 'value': 30})
            browser.append(self)
        def start(self):
            pass
        def close(self):
            pass
    class Capture:
        def __init__(self, callback, **kwargs):
            self.callback = callback
            self.checks = 0
        def start(self):
            for frame_id in (1, 2, 3):
                self.callback(SimpleNamespace(frame_id=frame_id, time=frame_id))
                frames.append(frame_id)
        def check(self):
            self.checks += 1
            if self.checks > 1:
                raise KeyboardInterrupt
        def close(self):
            pass
    class Writer:
        released = False
        def write(self, _):
            pass
        def release(self):
            self.released = True
    def make_writer(*_):
        writer = Writer()
        writers.append(writer)
        return writer
    monkeypatch.setattr(viewer, 'DiskSpaceGuard', Guard)
    monkeypatch.setattr(viewer, 'BrowserViewerServer', Browser)
    monkeypatch.setattr(viewer, 'CaptureLoop', Capture)
    monkeypatch.setattr(viewer, 'udp_payload', lambda packet: packet)
    for name in ('extract_temperature_c', 'extract_tilt_degrees', 'extract_roll_degrees'):
        monkeypatch.setattr(viewer, name, lambda _: None)
    monkeypatch.setattr(viewer, 'decode_packet_frame', lambda pkt, _: (pkt.frame_id, np.zeros((2, 3), np.uint8), b'', sonar_jpeg(0, (2, 3))))
    monkeypatch.setattr('live_viewer.recording.make_video_writer', make_writer)
    monkeypatch.setattr(viewer.cv2, 'destroyAllWindows', lambda: None)
    monkeypatch.setattr('sys.argv', ['viewer', '--iface', 'fake', '--web-only', '--no-echogram',
        '--autosave-raw', '--save-root', str(tmp_path), '--no-save-prompt', '--paths-confirmed'])
    assert viewer.main() == 0
    status = browser[0].state.snapshot()[1]
    assert failure in status['recording_error']
    assert status['gain'] == 30  # later controls do not clear the failure
    assert not status['recording'] and not status['autosave_raw']
    assert frames == [1, 2, 3]
    assert len(list(tmp_path.rglob('frame_*.jpg'))) == 1
    assert writers and all(writer.released for writer in writers)


def test_controller_startup_does_not_traverse_existing_recordings(tmp_path, monkeypatch):
    import browser_controller as controller
    root = tmp_path / 'recordings'
    root.mkdir()
    archive = root / 'old-session'
    archive.mkdir()
    (archive / 'frame.png').write_bytes(b'original capture')
    def forbid_walk(*_, **__):
        raise AssertionError('startup traversed archive')
    monkeypatch.setattr('live_viewer.permissions.os.walk', forbid_walk)
    monkeypatch.setattr(controller, 'available_loopback_port', lambda _: 8766)
    class Server:
        server_port = 8765
        def __init__(self, *_):
            pass
        def serve_forever(self):
            raise KeyboardInterrupt
        def server_close(self):
            pass
    monkeypatch.setattr(controller, 'ThreadingHTTPServer', Server)
    monkeypatch.setattr('sys.argv', ['controller', '--recordings-root', str(root)])
    assert controller.main() == 0
    assert (archive / 'frame.png').read_bytes() == b'original capture'


def test_recovery_removes_only_the_owned_scoped_route(tmp_path, monkeypatch):
    network = FakeNetwork()
    route = ['']
    base_run = network.run
    def run(command, **kwargs):
        if command[:3] == ['route', '-n', 'get']:
            network.commands.append(command)
            return SimpleNamespace(returncode=0, stdout=route[0], stderr='')
        if command[:3] == ['route', '-n', 'delete']:
            network.commands.append(command)
            route[0] = ''
            return SimpleNamespace(returncode=0, stdout='', stderr='')
        return base_run(command, **kwargs)
    monkeypatch.setattr('network_recovery.subprocess.run', run)
    recovery = NetworkRecovery(tmp_path / 'network.json')
    recovery.begin('en9')
    recovery.prepare_route('en9')
    route[0] = 'destination: 172.16.0.0\nmask: 255.255.0.0\ninterface: en9\n'
    recovery.restore()
    assert not route[0]
    assert ['route', '-n', 'delete', '-net', '172.16.0.0/16', '-ifscope', 'en9'] in network.commands
    route[0] = 'destination: 172.16.0.0\nmask: 255.255.0.0\ninterface: en9\n'
    recovery.begin('en9')
    recovery.prepare_route('en9')  # preexisting route belongs to the user
    network.commands.clear()
    recovery.restore()
    assert route[0]
    assert not any(command[:3] == ['route', '-n', 'delete'] for command in network.commands)


def test_each_recording_clip_saves_frames_to_its_own_folder(tmp_path):
    from live_viewer.recording import RecordingState

    frames = tmp_path / 'frames_2026-12-17_223948'

    def jpeg_only():
        return RecordingState(tmp_path / 'sonar.mp4', 20.0, 'raw video',
                              video_enabled=False, frames_root=frames)

    def record_clip(recording, value):
        recording.start((2, 3))
        folder = recording.active_frames_dir
        assert folder.parent == frames and folder.name == recording.active_path.stem
        save_frame_file(folder, 7, sonar_jpeg(value, (2, 3)), b'', value)
        recording.stop()
        return folder.name

    recording = jpeg_only()
    assert [record_clip(recording, value) for value in (10, 20)] == ['sonar', 'sonar_002']
    # Applying the same output paths again restarts the clip counter, and so
    # does restarting the viewer; frame IDs repeat too. Nothing is mixed.
    recording.clip_index = 0
    again = [record_clip(recording, value) for value in (30, 40)]
    again.append(record_clip(jpeg_only(), 50))
    assert len(set(again) | {'sonar', 'sonar_002'}) == 5
    folders = sorted(frames.iterdir())
    assert len(folders) == 5
    assert all(len(list(folder.glob('frame_*.jpg'))) == 1 for folder in folders)
    assert all((folder / 'frame_000007.jpg').exists() for folder in folders)


def test_clip_frame_folders_follow_rollover_and_share_their_videos_name(tmp_path, monkeypatch):
    from live_viewer import recording as recording_module
    from live_viewer.recording import RecordingState

    class Writer:
        def write(self, frame):
            pass

        def release(self):
            pass

    def open_writer(path, _fps, _size):
        path.touch()
        return Writer()

    monkeypatch.setattr(recording_module, 'make_video_writer', open_writer)
    clock = [1000.0]
    monkeypatch.setattr(recording_module.time, 'time', lambda: clock[0])
    frames = tmp_path / 'frames'
    frame = np.zeros((2, 3, 3), np.uint8)

    def videos():
        return sorted(p.name for p in tmp_path.glob('sonar*.mp4'))

    def folders():
        return sorted(p.name for p in frames.iterdir())

    # A JPEG-only clip takes the name "sonar" without writing sonar.mp4.
    jpeg_only = RecordingState(tmp_path / 'sonar.mp4', 20.0, 'raw video',
                               video_enabled=False, frames_root=frames)
    jpeg_only.toggle_requested()
    assert jpeg_only.record(frame) is None
    assert jpeg_only.finish() is None
    assert (videos(), folders()) == ([], ['sonar'])

    # Video and JPEG frames, autosaving every five minutes. The first clip
    # must not write sonar.mp4 beside the earlier clip's sonar/ folder.
    recording = RecordingState(tmp_path / 'sonar.mp4', 20.0, 'raw video',
                               auto_segment_seconds=300, frames_root=frames)
    assert recording.record(frame) is None
    first = recording.active_frames_dir
    assert (recording.active_path.name, first.name) == ('sonar_002.mp4', 'sonar_002')
    clock[0] += 299
    assert recording.record(frame) is None
    # A changed frames folder applies from the next clip, not mid-clip.
    recording.frames_root = tmp_path / 'elsewhere'
    assert recording.record(frame) is None
    assert recording.active_frames_dir == first
    recording.frames_root = frames
    clock[0] += 2
    assert recording.record(frame) is None
    # Clip 2 would be sonar_002, which this session's first clip had to take.
    assert (recording.active_path.name, recording.active_frames_dir.name) == (
        'sonar_002_002.mp4', 'sonar_002_002')
    assert recording.finish() is None
    assert videos() == ['sonar_002.mp4', 'sonar_002_002.mp4']
    assert folders() == ['sonar', 'sonar_002', 'sonar_002_002']
    assert not (tmp_path / 'elsewhere').exists()

    # Video only: no frame folder is made, and the video does not take the
    # name of a folder that holds another clip's frames.
    video_only = RecordingState(tmp_path / 'sonar.mp4', 20.0, 'raw video',
                                frames_enabled=False, frames_root=frames)
    video_only.toggle_requested()
    assert video_only.record(frame) is None
    assert video_only.active_frames_dir is None
    assert video_only.finish() is None
    assert videos() == ['sonar_002.mp4', 'sonar_002_002.mp4', 'sonar_003.mp4']
    assert folders() == ['sonar', 'sonar_002', 'sonar_002_002']

    # Two writers asking for the same clip never share a name.
    reserved = [recording_module.reserve_clip(tmp_path / 'sonar.mp4', frames, True, True)
                for _ in range(2)]
    assert [(video.name, folder.name) for video, folder in reserved] == [
        ('sonar_004.mp4', 'sonar_004'), ('sonar_005.mp4', 'sonar_005')]


@pytest.fixture
def fake_video_writer(monkeypatch):
    from live_viewer import recording as recording_module

    class Writer:
        def write(self, frame):
            pass

        def release(self):
            pass

    def open_writer(path, _fps, _size):
        path.write_bytes(b'video')
        return Writer()

    monkeypatch.setattr(recording_module, 'make_video_writer', open_writer)


@pytest.mark.parametrize('first,second', [
    ('video', 'both'), ('both', 'video'), ('video', 'frames'), ('frames', 'video'),
    ('frames', 'both'), ('both', 'both'),
])
def test_recorders_running_at_once_never_share_a_clip_name(
    tmp_path, fake_video_writer, first, second,
):
    """A video only reaches its final name when its clip ends."""
    from live_viewer.recording import RecordingState

    frames = tmp_path / 'frames'
    frame = np.zeros((2, 3, 3), np.uint8)

    def recorder(mode):
        state = RecordingState(tmp_path / 'sonar.mp4', 20.0, 'raw video',
                               video_enabled=mode != 'frames',
                               frames_enabled=mode != 'video', frames_root=frames)
        state.toggle_requested()
        assert state.record(frame) is None
        return state

    one, two = recorder(first), recorder(second)
    assert (one.active_path.name, two.active_path.name) == ('sonar.mp4', 'sonar_002.mp4')
    # Whichever ends first, each keeps the name it claimed for both outputs.
    for state in (two, one):
        folder = state.active_frames_dir
        assert state.finish() is None
        assert (folder is not None) is state.frames_enabled
        if folder is not None:
            assert folder == frames / state.active_path.stem
        assert state.active_path.exists() is state.video_enabled
    assert not list(tmp_path.glob('*.inprogress*'))
    assert sorted(p.name for p in tmp_path.glob('sonar*.mp4')) == [
        name for mode, name in ((first, 'sonar.mp4'), (second, 'sonar_002.mp4'))
        if mode != 'frames']
    assert sorted(p.name for p in frames.iterdir()) == [
        name for mode, name in ((first, 'sonar'), (second, 'sonar_002'))
        if mode != 'video']


@pytest.mark.parametrize('with_frames', [False, True])
def test_the_first_clip_in_a_folder_that_does_not_exist_yet_is_recorded(
    tmp_path, fake_video_writer, with_frames,
):
    from live_viewer.recording import RecordingState

    video = tmp_path / 'new' / 'nested' / 'sonar.mp4'
    frames = tmp_path / 'other' / 'frames'
    recording = RecordingState(video, 20.0, 'raw video', auto_segment_seconds=300,
                               frames_root=frames if with_frames else None,
                               frames_enabled=with_frames)
    assert recording.record(np.zeros((2, 3, 3), np.uint8)) is None
    assert recording.active and recording.frames_error is None
    assert recording.active_frames_dir == (frames / 'sonar' if with_frames else None)
    assert recording.finish() is None
    assert [p.name for p in video.parent.iterdir()] == ['sonar.mp4']


def test_a_frame_folder_that_cannot_be_made_does_not_stop_the_video(
    tmp_path, fake_video_writer,
):
    from live_viewer.recording import RecordingState

    blocked = tmp_path / 'frames'
    blocked.write_text('a file where the frames folder should be')
    frame = np.zeros((2, 3, 3), np.uint8)

    recording = RecordingState(tmp_path / 'sonar.mp4', 20.0, 'raw video',
                               auto_segment_seconds=300, frames_root=blocked)
    assert recording.record(frame) is None
    # Video autosave carries on; the caller reports the frames separately.
    assert recording.active and recording.auto_segment_seconds == 300
    assert recording.active_frames_dir is None
    assert isinstance(recording.frames_error, OSError)
    assert recording.finish() is None
    assert [p.name for p in tmp_path.glob('sonar*.mp4')] == ['sonar.mp4']

    # With nothing else to record, the failure does stop the recording.
    jpeg_only = RecordingState(tmp_path / 'other.mp4', 20.0, 'raw video',
                               video_enabled=False, frames_root=blocked)
    jpeg_only.toggle_requested()
    assert 'recording failed' in jpeg_only.record(frame)
    assert not jpeg_only.active
    assert not list(tmp_path.glob('*.inprogress*'))
