#!/bin/sh
# 2v2 shoot — joint MAPPO (no self-play), easier to converge than FSP self-play.
# Kaggle / local: run from scripts/

env="MultipleCombat"
scenario="2v2/ShootMissile/HierarchySelfplay"
algo="mappo"
exp="kaggle_2v2_joint"
seed=0

echo "Joint training (no self-play): ${scenario}"
python -u train/train_jsbsim.py \
  --env-name ${env} \
  --algorithm-name ${algo} \
  --scenario-name ${scenario} \
  --experiment-name ${exp} \
  --seed ${seed} \
  --n-training-threads 1 \
  --n-rollout-threads 8 \
  --cuda \
  --log-interval 1 \
  --save-interval 10 \
  --num-mini-batch 5 \
  --buffer-size 3000 \
  --num-env-steps 1e7 \
  --lr 1e-4 \
  --gamma 0.99 \
  --ppo-epoch 2 \
  --clip-params 0.1 \
  --max-grad-norm 2 \
  --entropy-coef 5e-3 \
  --hidden-size "128 128" \
  --act-hidden-size "128 128" \
  --recurrent-hidden-size 128 \
  --recurrent-hidden-layers 1 \
  --data-chunk-length 8 \
  --use-prior \
  --team-size 2 \
  --use-eval \
  --n-eval-rollout-threads 1 \
  --eval-interval 5 \
  --eval-episodes 3 \
  --use-swanlab \
  --user-name kaggle
