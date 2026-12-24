module Druid
  module Historical
    # Return heap_memory_kb and processing_memory_b (size of one processing buffer)
    #
    # Druid needs (threads + merge buffers + 1) processing buffers off the heap,
    # and recommends 250mb * (processing.numThreads) for the heap. The heap is
    # reserved first (at most 40% of the memory of the service), and the buffers
    # share the rest, so heap + buffers never exceed memory_kb: with little
    # memory the buffers get smaller instead of leaving the heap with nothing.
    def compute_memory(memory_kb, threads, num_merge_buffers = [threads / 4, 2].max,
                       max_heap_kb = 250 * 1024 * threads, max_processing_kb = 1 * 1024 * 1024,
                       min_processing_kb = 64 * 1024, max_heap_ratio = 0.4)
      buffers = threads + num_merge_buffers + 1
      heap = [max_heap_kb, (memory_kb * max_heap_ratio).to_i].min
      processing = ((memory_kb - heap) / buffers).to_i
      processing = processing.clamp(min_processing_kb, max_processing_kb)
      # Not even the minimum buffers fit: use what is left, the heap is kept
      processing = [((memory_kb - heap) / buffers).to_i, 1024].max if heap + buffers * processing > memory_kb

      [heap, (processing * 1024)]
    end
  end
end
