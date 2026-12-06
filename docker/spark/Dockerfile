FROM apache/spark:3.5.10-scala2.12-java17-python3-ubuntu

USER root

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        curl \
        ca-certificates \
        software-properties-common \
        build-essential \
    && add-apt-repository -y ppa:deadsnakes/ppa \
    && apt-get update \
    && apt-get install -y --no-install-recommends python3.11 python3.11-venv python3.11-dev \
    && curl -sS https://bootstrap.pypa.io/get-pip.py | python3.11 \
    && ln -sfn /usr/bin/python3.11 /usr/local/bin/python3 \
    && rm -rf /var/lib/apt/lists/*

COPY docker/spark/requirements.txt /tmp/spark-requirements.txt
RUN python3.11 -m pip install --no-cache-dir -r /tmp/spark-requirements.txt

# GraphFrames jar for Spark 3.5 / Scala 2.12
ADD https://repos.spark-packages.org/graphframes/graphframes/0.8.3-spark3.5-s_2.12/graphframes-0.8.3-spark3.5-s_2.12.jar /opt/spark/jars/graphframes-0.8.3-spark3.5-s_2.12.jar
RUN chmod 644 /opt/spark/jars/graphframes-0.8.3-spark3.5-s_2.12.jar

ENV SPARK_HOME=/opt/spark \
    PYTHONPATH=/opt/arxivlens \
    PYSPARK_PYTHON=python3.11 \
    PYSPARK_DRIVER_PYTHON=python3.11

WORKDIR /opt/arxivlens
USER spark
