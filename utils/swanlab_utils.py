"""
SwanLab utility functions for experiment tracking.
"""
import logging
import os
import re
import socket
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Pattern, Tuple

try:
    import swanlab
    HAS_SWANLAB = True
except ImportError:
    swanlab = None
    HAS_SWANLAB = False

HAS_TORCH = False
HAS_PYNVML = False


METRIC_PROFILE_CORE = "core"
METRIC_PROFILE_DIAGNOSE = "diagnose"
METRIC_PROFILE_FULL = "full"
_VALID_METRIC_PROFILES = {
    METRIC_PROFILE_CORE,
    METRIC_PROFILE_DIAGNOSE,
    METRIC_PROFILE_FULL,
}
_METRIC_PROFILE_PATTERNS: Dict[str, List[str]] = {
    METRIC_PROFILE_CORE: [
        r"^train/value_loss$",
        r"^train/policy_loss$",
        r"^train/policy_entropy_loss$",
        r"^train/approx_kl$",
        r"^train/explained_variance$",
        r"^train/critic_loss$",
        r"^train/actor_loss$",
        r"^episode/episode_reward$",
        r"^episode/episode_length$",
        r"^episode/average_episode_rewards$",
        r"^eval/eval_average_episode_rewards$",
        r"^eval/eval_reward$",
        r"^eval/subsystem/",
        r"^eval/latest_elo$",
        r"^selfplay/recent_win_rate$",
        r"^selfplay/recent_lose_rate$",
        r"^selfplay/win_rate$",
        r"^selfplay/total_games$",
        r"^selfplay_pool/size$",
        r"^best/eval_reward$",
        r"^best/eval_epoch$",
        r"^best/train_reward$",
        r"^best/train_epoch$",
        r"^progress/fps$",
        r"^progress/eta_hours$",
        r"^progress/elapsed_hours$",
        r"^progress/progress_percent$",
        r"^train/learning_rate$",
        r"^train/learning_rate_group\d+$",
        r"^train/actor_learning_rate$",
        r"^train/critic_learning_rate$",
        r"^train/actor_grad_norm$",
        r"^train/critic_grad_norm$",
        r"^train/actor_updates$",
        r"^train/alpha$",
    ],
    METRIC_PROFILE_DIAGNOSE: [
        r"^train/clip_fraction$",
        r"^train/target_q_mean$",
        r"^train/q1_value$",
        r"^train/q2_value$",
    ],
}
_COMPILED_PROFILE_PATTERNS: Dict[str, List[Pattern[str]]] = {}


def _prepare_windows_swanlab_env():
    """Avoid Git metadata and GBK console errors when initializing SwanLab on Windows."""
    if os.name != "nt":
        return
    os.environ.setdefault("SWANLAB_DISABLE_GIT", "True")
    os.environ.setdefault("PYTHONUTF8", "1")
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _normalize_metrics_profile(profile: Optional[str]) -> str:
    profile_name = (profile or METRIC_PROFILE_CORE).strip().lower()
    if profile_name not in _VALID_METRIC_PROFILES:
        return METRIC_PROFILE_CORE
    return profile_name


def _get_profile_patterns(profile: str) -> List[Pattern[str]]:
    profile_name = _normalize_metrics_profile(profile)
    if profile_name == METRIC_PROFILE_FULL:
        return []
    if profile_name not in _COMPILED_PROFILE_PATTERNS:
        rules = list(_METRIC_PROFILE_PATTERNS.get(METRIC_PROFILE_CORE, []))
        if profile_name == METRIC_PROFILE_DIAGNOSE:
            rules.extend(_METRIC_PROFILE_PATTERNS.get(METRIC_PROFILE_DIAGNOSE, []))
        _COMPILED_PROFILE_PATTERNS[profile_name] = [re.compile(p) for p in rules]
    return _COMPILED_PROFILE_PATTERNS[profile_name]


def _coerce_log_value(value: Any) -> Optional[float]:
    """Convert numpy/torch scalars to Python float for SwanLab."""
    if value is None:
        return None
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    if hasattr(value, "item"):
        try:
            scalar = value.item()
            if isinstance(scalar, bool):
                return float(scalar)
            return float(scalar)
        except (TypeError, ValueError):
            pass
    try:
        arr = np.asarray(value)
        if arr.ndim == 0:
            return float(arr)
    except (TypeError, ValueError):
        pass
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _sanitize_metrics(metrics: Dict[str, Any]) -> Dict[str, Any]:
    sanitized = {}
    for key, value in metrics.items():
        coerced = _coerce_log_value(value)
        if coerced is not None:
            sanitized[key] = coerced
    return sanitized


def _augment_metrics(metrics: Dict[str, Any]) -> Dict[str, Any]:
    augmented = dict(metrics)

    if 'selfplay_pool/size' not in augmented:
        ego_size = augmented.get('selfplay_pool/ego_size')
        enm_size = augmented.get('selfplay_pool/enm_size')
        if ego_size is not None and enm_size is not None:
            augmented['selfplay_pool/size'] = ego_size + enm_size

    if 'lr/actor' in augmented and 'train/actor_learning_rate' not in augmented:
        augmented['train/actor_learning_rate'] = augmented['lr/actor']
    if 'lr/critic' in augmented and 'train/critic_learning_rate' not in augmented:
        augmented['train/critic_learning_rate'] = augmented['lr/critic']

    return augmented


def _filter_metrics_by_profile(metrics: Dict[str, Any], profile: str) -> Dict[str, Any]:
    profile_name = _normalize_metrics_profile(profile)
    if profile_name == METRIC_PROFILE_FULL:
        return metrics

    patterns = _get_profile_patterns(profile_name)
    filtered = {}
    for key, value in metrics.items():
        for pattern in patterns:
            if pattern.match(key):
                filtered[key] = value
                break
    return filtered


def prepare_metrics_for_logging(metrics: Dict[str, Any], profile: Optional[str]) -> Dict[str, Any]:
    augmented = _augment_metrics(metrics)
    return _filter_metrics_by_profile(augmented, _normalize_metrics_profile(profile))


DEFAULT_METRIC_CATEGORIES = {
    'train': [
        r'^value_loss$',
        r'^policy_loss$',
        r'^policy_entropy_loss$',
        r'^actor_grad_norm$',
        r'^critic_grad_norm$',
        r'^ratio$',
        r'^average_episode_length$',
        r'^average_heading_turns$',
        r'^learning_rate.*$',
        r'^approx_kl$',
        r'^clip_fraction$',
        r'^explained_variance$',
        r'^critic_loss$',
        r'^actor_loss$',
        r'^alpha$',
        r'^alpha_loss$',
        r'^entropy$',
        r'^log_probs$',
        r'^q1_value$',
        r'^q2_value$',
        r'^target_q_mean$',
        r'^actor_updates$',
        r'^value_normalizer_mean$',
        r'^value_normalizer_std$',
        r'^actor_learning_rate$',
        r'^critic_learning_rate$',
    ],
    'eval': [
        r'^eval_.*',
        r'^latest_elo$',
        r'^k_factor$',
    ],
    'episode': [
        r'^episode_reward$',
        r'^episode_length$',
        r'^average_episode_rewards$',
        r'^episode_.*',
    ],
    'epoch': [
        r'^epoch_.*',
    ],
    'reward': [
        r'^reward_.*',
        r'^rolling_.*',
    ],
    'selfplay': [
        r'^win_rate$',
        r'^lose_rate$',
        r'^tie_rate$',
        r'^elo.*$',
    ],
    'system': [
        r'^cpu_.*',
        r'^memory_.*',
        r'^gpu_.*',
    ],
    'progress': [
        r'^fps$',
        r'^eta.*$',
        r'^elapsed.*$',
        r'^buffer_size$',
        r'^episodes$',
    ],
}

_COMPILED_CATEGORY_RULES: Optional[Dict[str, list]] = None


def _get_compiled_rules(category_rules: Optional[Dict[str, list]] = None) -> Dict[str, list]:
    global _COMPILED_CATEGORY_RULES

    if category_rules is not None:
        return {cat: [re.compile(p) for p in patterns] for cat, patterns in category_rules.items()}

    if _COMPILED_CATEGORY_RULES is None:
        _COMPILED_CATEGORY_RULES = {
            cat: [re.compile(p) for p in patterns]
            for cat, patterns in DEFAULT_METRIC_CATEGORIES.items()
        }
    return _COMPILED_CATEGORY_RULES


def categorize_metrics(metrics: Dict[str, Any],
                       category_rules: Optional[Dict[str, list]] = None) -> Dict[str, Any]:
    compiled_rules = _get_compiled_rules(category_rules)
    categorized_metrics = {}

    for metric_name, metric_value in metrics.items():
        if '/' in metric_name:
            categorized_metrics[metric_name] = metric_value
            continue

        categorized = False
        for category, patterns in compiled_rules.items():
            for pattern in patterns:
                if pattern.match(metric_name):
                    categorized_metrics[f"{category}/{metric_name}"] = metric_value
                    categorized = True
                    break
            if categorized:
                break

        if not categorized:
            categorized_metrics[metric_name] = metric_value

    return categorized_metrics


class SwanLabTracker:
    def __init__(self, all_args, run_dir: Path):
        self.all_args = all_args
        self.run_dir = run_dir
        self.use_swanlab = getattr(all_args, 'use_swanlab', False) and HAS_SWANLAB
        self.metrics_profile = _normalize_metrics_profile(
            getattr(all_args, 'swanlab_metrics_profile', METRIC_PROFILE_CORE)
        )
        self.best_train_reward = float('-inf')
        self.best_train_epoch = -1
        self.best_eval_reward = float('-inf')
        self.best_eval_epoch = -1
        self.start_time = None
        self.max_recent_episodes = 100
        self.recent_episode_rewards: deque = deque(maxlen=self.max_recent_episodes)
        self.win_count = 0
        self.lose_count = 0
        self.tie_count = 0
        self.recent_results: deque = deque(maxlen=20)

    def start_training(self):
        self.start_time = time.time()

    def log_metrics(self, metrics: dict, step: int, use_categories: bool = True,
                    category_rules: Optional[Dict[str, list]] = None,
                    apply_profile: bool = True):
        if self.use_swanlab:
            try:
                if use_categories:
                    metrics = categorize_metrics(metrics, category_rules)
                if apply_profile:
                    metrics = prepare_metrics_for_logging(metrics, self.metrics_profile)
                metrics = _sanitize_metrics(metrics)
                if metrics:
                    swanlab.log(metrics, step=step)
            except Exception as e:
                logging.warning(f"Failed to log metrics to SwanLab: {e}")

    def log_training_progress(self, current_steps: int, total_steps: int, step: int):
        if not self.use_swanlab or self.start_time is None:
            return

        elapsed_time = time.time() - self.start_time
        fps = current_steps / elapsed_time if elapsed_time > 0 else 0
        progress_metrics = {
            'progress/fps': fps,
            'progress/elapsed_hours': elapsed_time / 3600,
            'progress/progress_percent': (current_steps / total_steps) * 100 if total_steps > 0 else 0,
        }
        if fps > 0 and total_steps > current_steps:
            progress_metrics['progress/eta_hours'] = (total_steps - current_steps) / fps / 3600

        self.log_metrics(progress_metrics, step, use_categories=False)

    def log_selfplay_results(self, wins: int, losses: int, ties: int, step: int):
        self.win_count += wins
        self.lose_count += losses
        self.tie_count += ties
        total_games = self.win_count + self.lose_count + self.tie_count

        self.recent_results.append((wins, losses, ties))
        window_wins = sum(r[0] for r in self.recent_results)
        window_losses = sum(r[1] for r in self.recent_results)
        window_ties = sum(r[2] for r in self.recent_results)
        window_total = window_wins + window_losses + window_ties

        if not self.use_swanlab:
            return

        selfplay_metrics = {
            'selfplay/win_rate': self.win_count / total_games if total_games > 0 else 0,
            'selfplay/lose_rate': self.lose_count / total_games if total_games > 0 else 0,
            'selfplay/tie_rate': self.tie_count / total_games if total_games > 0 else 0,
            'selfplay/total_games': total_games,
            'selfplay/recent_win_rate': window_wins / window_total if window_total > 0 else 0,
            'selfplay/recent_lose_rate': window_losses / window_total if window_total > 0 else 0,
            'selfplay/recent_wins': wins,
            'selfplay/recent_losses': losses,
            'selfplay/recent_ties': ties,
        }
        self.log_metrics(selfplay_metrics, step, use_categories=False)

    def check_best_model(self, current_reward: float, epoch: int, source: str = 'train') -> bool:
        if source == 'eval':
            is_best = current_reward > self.best_eval_reward
            if is_best:
                self.best_eval_reward = current_reward
                self.best_eval_epoch = epoch
                if self.use_swanlab:
                    self.log_metrics({
                        'best/eval_reward': self.best_eval_reward,
                        'best/eval_epoch': self.best_eval_epoch,
                    }, epoch, use_categories=False)
                    logging.info(
                        f"New best eval model! Reward: {self.best_eval_reward:.4f} at step {epoch}"
                    )
        else:
            is_best = current_reward > self.best_train_reward
            if is_best:
                self.best_train_reward = current_reward
                self.best_train_epoch = epoch
                if self.use_swanlab:
                    self.log_metrics({
                        'best/train_reward': self.best_train_reward,
                        'best/train_epoch': self.best_train_epoch,
                    }, epoch, use_categories=False)
                    logging.info(
                        f"New best train model! Reward: {self.best_train_reward:.4f} at step {epoch}"
                    )
        return is_best


def setup_run_dir(all_args, base_run_dir: Path) -> Tuple[Path, Optional[object]]:
    if not base_run_dir.exists():
        base_run_dir.mkdir(parents=True, exist_ok=True)

    if all_args.use_swanlab:
        if not HAS_SWANLAB:
            logging.error("SwanLab is not installed. Install with: pip install swanlab")
            logging.warning("Continuing without SwanLab tracking...")
            all_args.use_swanlab = False
        else:
            try:
                _prepare_windows_swanlab_env()

                description_parts = [
                    f"Host: {socket.gethostname()}",
                    f"Scenario: {getattr(all_args, 'scenario_name', 'N/A')}",
                    f"Algorithm: {all_args.algorithm_name}",
                ]
                if hasattr(all_args, 'use_selfplay') and all_args.use_selfplay:
                    description_parts.append(f"Selfplay: {all_args.selfplay_algorithm}")

                swanlab_mode = getattr(all_args, 'swanlab_mode', 'cloud')
                logging.info(f"Initializing SwanLab in '{swanlab_mode}' mode...")

                run = swanlab.init(
                    config=all_args.__dict__,
                    project=all_args.env_name,
                    experiment_name=f"{all_args.experiment_name}_seed{all_args.seed}",
                    description=" | ".join(description_parts),
                    logdir=str(base_run_dir),
                    mode=swanlab_mode
                )

                run_dir = None
                try:
                    if hasattr(run, 'public') and hasattr(run.public, 'run_dir'):
                        run_dir = Path(run.public.run_dir)
                    elif hasattr(run, 'run_dir'):
                        run_dir = Path(run.run_dir)
                except Exception:
                    pass

                if run_dir is None or not run_dir.exists():
                    run_dirs = [d for d in base_run_dir.iterdir()
                                if d.is_dir() and d.name.startswith('run-')]
                    if run_dirs:
                        run_dirs.sort(key=lambda x: x.stat().st_mtime, reverse=True)
                        run_dir = run_dirs[0]
                    else:
                        run_dir = base_run_dir

                if not run_dir.exists():
                    run_dir.mkdir(parents=True, exist_ok=True)

                return run_dir, run
            except Exception as e:
                logging.error(f"Failed to initialize SwanLab: {e}")
                if getattr(all_args, 'swanlab_mode', 'cloud') == 'local':
                    logging.warning(
                        "Local mode may require: pip install \"swanlab[dashboard]\""
                    )
                logging.warning("Continuing without SwanLab tracking...")
                all_args.use_swanlab = False

    if not base_run_dir.exists():
        curr_run = 'run1'
    else:
        exst_run_nums = []
        for folder in base_run_dir.iterdir():
            name = str(folder.name)
            if name.startswith('run') and not name.startswith('run-'):
                suffix = name[3:]
                if suffix.isdigit():
                    exst_run_nums.append(int(suffix))
        if len(exst_run_nums) == 0:
            curr_run = 'run1'
        else:
            curr_run = 'run%i' % (max(exst_run_nums) + 1)

    run_dir = base_run_dir / curr_run
    if not run_dir.exists():
        run_dir.mkdir(parents=True, exist_ok=True)

    return run_dir, None


def finish_swanlab(all_args):
    if all_args.use_swanlab and HAS_SWANLAB:
        try:
            swanlab.finish()
        except Exception as e:
            logging.warning(f"Failed to finish SwanLab: {e}")


def log_swanlab(all_args, metrics: dict, step: int,
                use_categories: bool = True,
                category_rules: Optional[Dict[str, list]] = None):
    if all_args.use_swanlab and HAS_SWANLAB:
        try:
            if use_categories:
                metrics = categorize_metrics(metrics, category_rules)

            profile = getattr(all_args, 'swanlab_metrics_profile', METRIC_PROFILE_CORE)
            metrics = prepare_metrics_for_logging(metrics, profile)
            metrics = _sanitize_metrics(metrics)
            if metrics:
                swanlab.log(metrics, step=step)
        except Exception as e:
            logging.warning(f"Failed to log metrics to SwanLab: {e}")


def create_tracker(all_args, run_dir: Path) -> SwanLabTracker:
    return SwanLabTracker(all_args, run_dir)
