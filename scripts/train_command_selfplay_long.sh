#!/bin/sh
# Long-run validation: 3v3 CommandSelfplay full stack (sensor + formation + command + coordination + shoot)

env="MultipleCombat"
scenario="3v3/ShootMissile/CommandSelfplay"
algo="mappo"
exp="command_long"
seed=1

echo "Long train: ${env} / ${scenario} / ${algo} / ${exp} / seed=${seed}"

python scripts/train/train_jsbsim.py \
    --env-name "${env}" --algorithm-name "${algo}" --scenario-name "${scenario}" \
    --experiment-name "${exp}" --seed "${seed}" \
    --n-training-threads 4 --n-rollout-threads 4 \
    --num-env-steps 1e6 \
    --buffer-size 3000 --num-mini-batch 5 \
    --log-interval 5 --save-interval 20 \
    --use-eval --n-eval-rollout-threads 1 --eval-interval 10 --eval-episodes 5 \
    --lr 3e-4 --gamma 0.99 --ppo-epoch 4 --clip-params 0.2 --max-grad-norm 2 --entropy-coef 1e-3 \
    --hidden-size "128 128" --act-hidden-size "128 128" \
    --recurrent-hidden-size 128 --recurrent-hidden-layers 1 --data-chunk-length 8 \
    --use-selfplay --selfplay-algorithm fsp --n-choose-opponents 1
