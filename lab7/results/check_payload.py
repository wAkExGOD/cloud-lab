import grpc
import quote_pb2 as pb
import quote_pb2_grpc as rpc

with grpc.insecure_channel('127.0.0.1:50057') as channel:
    stub = rpc.QuoteServiceStub(channel)
    singles = list(stub.StreamTicks(pb.StreamRequest(symbol='GOLF', count=1003), timeout=5))
    assert len(singles) == 1003
    for size in (1, 10, 100, 1000):
        chunks = list(stub.StreamBatches(pb.BatchRequest(symbol='GOLF', count=1003, batch_size=size), timeout=5))
        assert [q for group in chunks for q in group.quotes] == singles
        lengths = [len(c.quotes) for c in chunks]
        assert lengths == [size] * (1003 // size) + ([1003 % size] if 1003 % size else [])
        print(f'batch={size}: Quote matched all 1003 by all fields and order; messages={len(chunks)}, last batch={lengths[-1]}')
    control = stub.StreamTicks(pb.StreamRequest(symbol='GOLF', count=1000, delay_ms=5), timeout=5)
    assert next(control).symbol == 'GOLF'
    assert control.cancel() and control.code() is grpc.StatusCode.CANCELLED
    print('Explicit cancellation after first Quote: CANCELLED (1)')
