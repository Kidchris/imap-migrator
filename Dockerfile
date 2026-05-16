FROM gilleslamiral/imapsync

USER root

RUN apt-get update && apt-get install -y \
    python3 python3-pip \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip3 install -r requirements.txt

COPY app/ /app/

RUN mkdir -p /app/data/logs

EXPOSE 5000

CMD ["python3", "main.py"]
