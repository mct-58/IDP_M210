class PoleVote:
    def __init__(self):
        self.northReadings = 0
        self.southReadings = 0
        self.noReadings = 0

    def add(self, reading):
        if reading is None:
            self.noReadings += 1
        if reading == 'south':
            self.southReadings += 1
        if reading == 'north':
            self.northReadings += 1

    def reset(self):
        self.northReadings = 0
        self.southReadings = 0
        self.noReadings = 0

    def result(self):
        # a pole only wins with more readings than each of the other two;
        # no readings or any tie = None (treated as a dummy, never a wrong depot)
        n, so, no = self.northReadings, self.southReadings, self.noReadings
        if n > so and n > no:
            return 'north'
        if so > n and so > no:
            return 'south'
        return None