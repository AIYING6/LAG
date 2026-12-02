import os
import sys
import csv
import torch
import numpy as np
sys.path.append(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from algorithms.utils.buffer import ReplayBuffer
from utils.swanlab_utils import create_tracker, log_swanlab
from runner.eval_trace import EvalTraceManager
import logging

def _t2n(x):
    return x.detach().cpu().numpy()


class Runner(object):
    def __init__(self, config):

        self.all_args = config['all_args']
        self.envs = config['envs']
        self.eval_envs = config['eval_envs']
        self.device = config['device']
        self.render_mode = config['render_mode']
        
        # Tacview render obj
        self.tacview = None
        if self.render_mode == "real_time":
            from runner.tacview import Tacview
            self.tacview = Tacview()

        # parameters
        self.env_name = self.all_args.env_name
        self.algorithm_name = self.all_args.algorithm_name
        self.experiment_name = self.all_args.experiment_name
        self.num_env_steps = int(self.all_args.num_env_steps)
        self.n_rollout_threads = self.all_args.n_rollout_threads
        self.n_eval_rollout_threads = self.all_args.n_eval_rollout_threads
        self.buffer_size = self.all_args.buffer_size
        self.use_swanlab = self.all_args.use_swanlab

        # interval
        self.save_interval = self.all_args.save_interval
        self.log_interval = self.all_args.log_interval
        self.use_eval = self.all_args.use_eval
        self.eval_interval = self.all_args.eval_interval
        self.eval_episodes = self.all_args.eval_episodes

        # dir
        self.model_dir = self.all_args.model_dir
        self.run_dir = config["run_dir"]
        self.save_dir = str(self.run_dir)
        if not os.path.exists(self.save_dir):
            os.makedirs(self.save_dir)

        self.load()
        if not hasattr(self, 'tracker'):
            self.tracker = create_tracker(self.all_args, self.run_dir)
        self.eval_trace = EvalTraceManager(self)

    def load(self):
        # algorithm
        if self.algorithm_name == "ppo":
            from ..algorithms.ppo.ppo_trainer import PPOTrainer as Trainer
            from ..algorithms.ppo.ppo_policy import PPOPolicy as Policy
        else:
            raise NotImplementedError
        self.policy = Policy(self.all_args,
                             self.envs.observation_space,
                             self.envs.action_space,
                             device=self.device)
        self.trainer = Trainer(self.all_args, self.policy, device=self.device)

        # buffer
        self.buffer = ReplayBuffer(self.all_args,
                                   self.envs.observation_space,
                                   self.envs.action_space)

        if self.model_dir is not None:
            self.restore()

    def run(self):
        raise NotImplementedError

    def warmup(self):
        raise NotImplementedError

    def collect(self, step):
        raise NotImplementedError

    def rollout(self):
        raise NotImplementedError

    @torch.no_grad()
    def compute(self):
        self.policy.prep_rollout()
        next_values = self.policy.get_values(np.concatenate(self.buffer.obs[-1]),
                                             np.concatenate(self.buffer.rnn_states_critic[-1]),
                                             np.concatenate(self.buffer.masks[-1]))
        next_values = np.array(np.split(_t2n(next_values), self.buffer.n_rollout_threads))
        self.buffer.compute_returns(next_values)

    def train(self):
        self.policy.prep_training()
        train_infos = self.trainer.train(self.policy, self.buffer)
        self.buffer.after_update()
        return train_infos

    def save(self):
        policy_actor = self.policy.actor
        torch.save(policy_actor.state_dict(), str(self.save_dir) + "/actor_latest.pt")
        policy_critic = self.policy.critic
        torch.save(policy_critic.state_dict(), str(self.save_dir) + "/critic_latest.pt")

    def restore(self):
        policy_actor_state_dict = torch.load(str(self.model_dir) + '/actor_latest.pt')
        self.policy.actor.load_state_dict(policy_actor_state_dict)
        policy_critic_state_dict = torch.load(str(self.model_dir) + '/critic_latest.pt')
        self.policy.critic.load_state_dict(policy_critic_state_dict)

    def log_info(self, infos, total_num_steps):
        if self.use_swanlab:
            if hasattr(self, 'tracker'):
                self.tracker.log_metrics(infos, total_num_steps)
            else:
                log_swanlab(self.all_args, infos, total_num_steps)
        else:
            metrics_path = os.path.join(self.save_dir, "metrics.csv")
            write_header = not os.path.exists(metrics_path)
            with open(metrics_path, "a", newline="") as handle:
                writer = csv.writer(handle)
                if write_header:
                    writer.writerow(["step", "metric", "value"])
                for key, value in infos.items():
                    try:
                        writer.writerow([total_num_steps, key, float(value)])
                    except (TypeError, ValueError):
                        continue

    def begin_training_tracking(self):
        self._completed_episode_returns = []
        self._rollout_episode_returns = None
        if hasattr(self, 'tracker'):
            self.tracker.start_training()

    def _track_step_rewards(self, rewards, dones):
        rewards = np.asarray(rewards, dtype=np.float32)
        dones = np.asarray(dones)
        if rewards.ndim == 2:
            rewards = rewards[..., np.newaxis]

        if self._rollout_episode_returns is None:
            self._rollout_episode_returns = np.zeros(
                (self.n_rollout_threads, rewards.shape[1], 1), dtype=np.float32
            )

        self._rollout_episode_returns += rewards
        dones_env = np.all(dones.squeeze(axis=-1), axis=-1)
        if np.any(dones_env):
            for env_idx in np.where(dones_env)[0]:
                self._completed_episode_returns.append(
                    float(self._rollout_episode_returns[env_idx].mean())
                )
            self._rollout_episode_returns[dones_env] = 0.0

    def _attach_episode_reward_metrics(self, train_infos):
        completed = getattr(self, '_completed_episode_returns', None) or []
        if completed:
            mean_reward = float(np.mean(completed))
            train_infos['episode_reward'] = mean_reward
            train_infos['average_episode_rewards'] = mean_reward
            if hasattr(self, 'tracker'):
                for value in completed:
                    self.tracker.recent_episode_rewards.append(value)
            self._completed_episode_returns = []
            return

        if 'average_episode_rewards' in train_infos:
            reward = float(train_infos['average_episode_rewards'])
        elif hasattr(self, 'buffer'):
            done_count = int((self.buffer.masks == False).sum())
            if done_count > 0:
                reward = float(self.buffer.rewards.sum() / done_count)
            else:
                reward = float(self.buffer.rewards.mean())
            train_infos['average_episode_rewards'] = reward
        else:
            return

        train_infos['episode_reward'] = reward

    def after_train_log(self, train_infos, total_num_steps):
        self._attach_episode_reward_metrics(train_infos)
        self.log_info(train_infos, total_num_steps)
        if not hasattr(self, 'tracker'):
            return
        self.tracker.log_training_progress(
            total_num_steps, self.num_env_steps, total_num_steps
        )
        reward = train_infos.get('episode_reward', train_infos.get('average_episode_rewards'))
        if reward is not None:
            self.tracker.check_best_model(float(reward), total_num_steps, source='train')

    def after_eval_log(self, eval_infos, total_num_steps, selfplay_wlt=None):
        reward = eval_infos.get('eval_average_episode_rewards')
        if reward is not None:
            reward_val = float(np.mean(reward)) if np.ndim(reward) else float(reward)
            eval_infos['eval_reward'] = reward_val
        self.log_info(eval_infos, total_num_steps)
        if not hasattr(self, 'tracker'):
            return
        reward = eval_infos.get('eval_reward', eval_infos.get('eval_average_episode_rewards'))
        if reward is not None:
            reward_val = float(np.mean(reward)) if np.ndim(reward) else float(reward)
            self.tracker.check_best_model(reward_val, total_num_steps, source='eval')
        if selfplay_wlt is not None:
            wins, losses, ties = selfplay_wlt
            self.tracker.log_selfplay_results(int(wins), int(losses), int(ties), total_num_steps)
        
    def render_with_tacview(self, data):
        """
        Send data to Tacview for real-time rendering.
        :param data: The data to be rendered, which can be a string or a specific structure.
        """
        if self.tacview:
            try:
                self.tacview.send_data_to_client(data)
            except Exception as e:
                logging.error(f"Tacview rendering error: {e}")
