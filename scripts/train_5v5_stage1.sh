#!/bin/sh
# Stage 1 — subsystems on, RL full control. Load Stage 0 checkpoint via --model-dir.

env="MultipleCombat"
scenario="5v5/ShootMissile/HierarchyTrainStage1"
algo="mappo"
exp="stage1"
seed=0
model_dir="../scripts/results/MultipleCombat/5v5/ShootMissile/HierarchySelfplay/mappo/stage0/run1"

echo "Stage 1: ${scenario} (model_dir=${model_dir})"
CUDA_VISIBLE_DEVICES=0 python train/train_jsbsim.py \
    --env-name ${env} --algorithm-name ${algo} --scenario-name ${scenario} --experiment-name ${exp} \
    --seed ${seed} --n-training-threads 1 --n-rollout-threads 32 --cuda --log-interval 1 --save-interval 1 \
    --num-mini-batch 5 --buffer-size 3000 --num-env-steps 3e7 \
    --lr 3e-4 --gamma 0.99 --ppo-epoch 4 --clip-params 0.2 --max-grad-norm 2 --entropy-coef 1e-3 \
    --hidden-size "128 128" --act-hidden-size "128 128" --recurrent-hidden-size 128 --recurrent-hidden-layers 1 --data-chunk-length 8 \
    --use-selfplay --selfplay-algorithm "fsp" --n-choose-opponents 1 \
    --use-eval --n-eval-rollout-threads 1 --eval-interval 1 --eval-episodes 1 \
    --use-prior --team-size 5 \
    --model-dir "${model_dir}" \
    --user-name "jyh" --use-swanlab
