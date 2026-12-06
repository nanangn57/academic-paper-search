FROM public.ecr.aws/lambda/python:3.12

COPY public_app/lambda/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY src/arxivlens/__init__.py ${LAMBDA_TASK_ROOT}/src/arxivlens/__init__.py
COPY src/arxivlens/rrf.py ${LAMBDA_TASK_ROOT}/src/arxivlens/rrf.py
COPY src/arxivlens/text.py ${LAMBDA_TASK_ROOT}/src/arxivlens/text.py
COPY src/arxivlens/public_search.py ${LAMBDA_TASK_ROOT}/src/arxivlens/public_search.py
COPY public_app/lambda/handler.py ${LAMBDA_TASK_ROOT}/handler.py
COPY public_data ${LAMBDA_TASK_ROOT}/data
COPY public_app/lambda/cpu-patch.txt /sys/devices/system/cpu/possible
COPY public_app/lambda/cpu-patch.txt /sys/devices/system/cpu/present

ENV ARXIVLENS_PUBLIC=${LAMBDA_TASK_ROOT}/data \
    OMP_NUM_THREADS=1 \
    OMP_WAIT_POLICY=PASSIVE \
    TOKENIZERS_PARALLELISM=false
CMD ["handler.handler"]
