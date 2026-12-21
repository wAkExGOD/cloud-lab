Сценарии лабораторной работы № 10. Команды для Docker Compose и
последовательность опытов приведены в ../../README.md.

Сценарии также можно запускать из этого каталога с boto3==1.40.76
и локальным эмулятором Moto на порту 5001:

  export AWS_ENDPOINT_URL=http://127.0.0.1:5001
  export AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test AWS_DEFAULT_REGION=us-east-1
  python3 kinesis_producer.py --variant 7 --shards 5 --per-symbol 300
  python3 kinesis_consumer.py
  python3 sqs_sns_demo.py
  python3 dlq_filter_demo.py --symbol GOLF --max-receive 2
  python3 lambda_handler.py --variant 7

Для чистого опыта используйте новое имя потока. Повторный запуск
производителя дописывает в существующий поток те же котировки.
